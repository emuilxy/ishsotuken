import io
import os
import uuid
from flask import Blueprint, request, jsonify, current_app
from PIL import Image, ImageOps
from routes import login_required
from models.post import (
    create_post_with_image,
    create_post_report,
    has_post_for_mission,
    count_user_posts_today,
    get_user_image_bytes_total,
    get_all_posts,
    get_post_by_id,
    delete_post,
    toggle_reaction,
    get_posts_by_following,
)
from models.mission import get_mission_by_id
from models.follow import get_following_ids

posts_bp = Blueprint("posts", __name__, url_prefix="/posts")

# 画像展開爆弾（Decompression Bomb）対策: 最大 2,500万ピクセル（約 5000x5000）までに制限
MAX_IMAGE_PIXELS = 25_000_000
Image.MAX_IMAGE_PIXELS = MAX_IMAGE_PIXELS

ALLOWED_EXTENSIONS = {"png", "jpg", "jpeg", "gif", "webp"}
MAX_COMMENT_LEN = 200
DAILY_POST_LIMIT = 20
MAX_USER_IMAGE_STORAGE_BYTES = 50 * 1024 * 1024  # 1ユーザーあたり画像総保存上限 50MB


def allowed_file(filename):
    """ファイルの拡張子が許可リストに含まれるか確認する。"""
    return "." in filename and filename.rsplit(".", 1)[1].lower() in ALLOWED_EXTENSIONS


def process_image(file_storage, max_size: int = 1920) -> tuple[bytes, str, str]:
    """画像を安全に検証・無害化して返す。
    - ピクセル総数上限検証（展開爆弾対策）
    - フォーマット検証（JPEG/PNG/GIF/WEBPのみ）
    - EXIF向き補正後にEXIFメタデータ（位置情報等）を完全破棄
    - 再エンコードで元バイナリ（ポリグロット要素）を破棄（アニメGIF/WebPは先頭フレーム静止画化）
    - 保存拡張子・MIMEタイプはアップロード名ではなく検証済み実フォーマットから決定
    """
    ALLOWED_FORMATS = {"JPEG", "PNG", "GIF", "WEBP"}
    FORMAT_TO_MIME = {
        "JPEG": "image/jpeg",
        "PNG":  "image/png",
        "GIF":  "image/gif",
        "WEBP": "image/webp",
    }
    FORMAT_TO_EXT = {
        "JPEG": "jpg",
        "PNG":  "png",
        "GIF":  "gif",
        "WEBP": "webp",
    }

    img = Image.open(file_storage.stream)
    orig_format = img.format

    if orig_format not in ALLOWED_FORMATS:
        raise ValueError("Unsupported image format")

    if img.width <= 0 or img.height <= 0 or (img.width * img.height) > MAX_IMAGE_PIXELS:
        raise ValueError("Image dimensions exceed maximum allowed pixels")

    # アニメーション画像の場合は先頭フレームを静止画として安全に取り出す
    if getattr(img, "is_animated", False):
        img.seek(0)

    try:
        img = ImageOps.exif_transpose(img)
    except Exception:
        pass

    if img.width > max_size or img.height > max_size:
        img.thumbnail((max_size, max_size), Image.LANCZOS)

    fmt = orig_format
    if fmt == "JPEG" and img.mode in ("RGBA", "LA", "P"):
        img = img.convert("RGB")
    elif fmt in ("GIF", "PNG", "WEBP") and img.mode not in ("RGB", "RGBA", "L", "P"):
        img = img.convert("RGBA")

    output = io.BytesIO()
    save_kwargs = {"format": fmt}
    if fmt == "JPEG":
        save_kwargs["quality"] = 85
        save_kwargs["optimize"] = True
    img.save(output, **save_kwargs)
    output.seek(0)

    return output.read(), FORMAT_TO_MIME[fmt], FORMAT_TO_EXT[fmt]


@posts_bp.route("", methods=["GET"])
def list_posts():
    """投稿一覧を返す（フィード画面用）。
    filter=following のときはフォロー中ユーザー＋自分の投稿のみ返す。
    """
    user_id, err = login_required()
    if err:
        return err

    filter_mode = request.args.get("filter", "all")

    if filter_mode == "following":
        following_ids = get_following_ids(user_id)
        posts = get_posts_by_following(user_id, following_ids)
    else:
        posts = get_all_posts(user_id)

    result = []
    for p in posts:
        post_dict = dict(p)
        post_dict["reacted_by_me"] = bool(p["reacted_by_me"])
        result.append(post_dict)

    return jsonify(result), 200


@posts_bp.route("", methods=["POST"])
def create():
    """達成投稿を作成する（1ミッションにつき1投稿、1日最大20件）。"""
    user_id, err = login_required()
    if err:
        return err

    mission_id = request.form.get("mission_id", type=int)
    comment    = (request.form.get("comment") or "").strip()

    if not mission_id:
        return jsonify({"error": "ミッションIDが必要です。"}), 400

    if len(comment) > MAX_COMMENT_LEN:
        return jsonify({"error": f"コメントは{MAX_COMMENT_LEN}文字以内にしてください。"}), 400

    mission = get_mission_by_id(mission_id, user_id)
    if mission is None:
        return jsonify({"error": "ミッションが見つかりません。"}), 404
    if not mission["is_completed"]:
        return jsonify({"error": "達成済みのミッションのみ共有できます。"}), 400

    if has_post_for_mission(mission_id):
        return jsonify({"error": "このミッションはすでに共有済みです。"}), 409

    if count_user_posts_today(user_id) >= DAILY_POST_LIMIT:
        return jsonify({"error": f"1日の投稿上限（{DAILY_POST_LIMIT}件）に達しました。"}), 429

    image_path = None
    filename = None
    content_type = None
    image_bytes = None

    if "image" in request.files:
        file = request.files["image"]
        if file and file.filename:
            if not allowed_file(file.filename):
                return jsonify({"error": "不正な画像ファイルです。有効な画像（png, jpg, gif, webp）を指定してください。"}), 400

            try:
                image_bytes, content_type, ext = process_image(file)
            except (Image.DecompressionBombError, ValueError, Exception):
                return jsonify({"error": "不正または破損した画像ファイルです。有効な画像を指定してください。"}), 400

            if get_user_image_bytes_total(user_id) + len(image_bytes) > MAX_USER_IMAGE_STORAGE_BYTES:
                return jsonify({"error": "保存可能な画像総容量の上限（50MB）に達しました。過去の画像付き投稿を削除してください。"}), 413

            filename   = f"{uuid.uuid4().hex}.{ext}"
            image_path = f"uploads/{filename}"

    # 1. 先に DB (posts + uploaded_images) を単一トランザクションで確定保存（孤児データ防止）
    post_id = create_post_with_image(
        user_id=user_id,
        mission_id=mission_id,
        comment=comment,
        image_path=image_path,
        image_filename=filename,
        image_content_type=content_type,
        image_bytes=image_bytes,
    )
    if post_id is None:
        return jsonify({"error": "このミッションはすでに共有済みです。"}), 409

    # 2. DB commit 成功後にのみローカルキャッシュ用ディスクへ書き出す
    if filename and image_bytes is not None:
        upload_dir = os.path.join(current_app.root_path, "static", "uploads")
        os.makedirs(upload_dir, exist_ok=True)
        try:
            with open(os.path.join(upload_dir, filename), "wb") as f:
                f.write(image_bytes)
        except OSError:
            pass

    post = get_post_by_id(post_id)
    post_dict = dict(post)
    post_dict["reacted_by_me"] = False
    return jsonify(post_dict), 201


@posts_bp.route("/<int:post_id>/react", methods=["POST"])
def react(post_id):
    """リアクションをトグルする（押したら追加、もう一度押したら取り消し）。"""
    user_id, err = login_required()
    if err:
        return err

    post = get_post_by_id(post_id)
    if post is None:
        return jsonify({"error": "投稿が見つかりません。"}), 404

    result = toggle_reaction(post_id, user_id)
    return jsonify(result), 200


@posts_bp.route("/<int:post_id>", methods=["DELETE"])
def remove_post(post_id):
    """自分の投稿を削除する。添付画像（DB・ディスク）も併せて削除する。"""
    user_id, err = login_required()
    if err:
        return err

    post = get_post_by_id(post_id)
    if post is None:
        return jsonify({"error": "投稿が見つかりません。"}), 404
    if post["user_id"] != user_id:
        return jsonify({"error": "他人の投稿は削除できません。"}), 403

    deleted_image_path = delete_post(post_id, user_id)
    if deleted_image_path is None:
        return jsonify({"error": "投稿の削除に失敗しました。"}), 404

    if deleted_image_path:
        fname      = os.path.basename(deleted_image_path)
        local_path = os.path.join(current_app.root_path, "static", "uploads", fname)
        if os.path.isfile(local_path):
            try:
                os.remove(local_path)
            except OSError:
                pass

    return jsonify({"message": "投稿を削除しました。"}), 200


@posts_bp.route("/<int:post_id>/report", methods=["POST"])
def report_post(post_id):
    """不適切な投稿を運営管理者へ通報する。"""
    user_id, err = login_required()
    if err:
        return err

    post = get_post_by_id(post_id)
    if post is None:
        return jsonify({"error": "投稿が見つかりません。"}), 404

    if post["user_id"] == user_id:
        return jsonify({"error": "自分の投稿は通報できません。"}), 400

    data = request.get_json(silent=True) or {}
    reason = (data.get("reason") or "").strip()
    if not reason:
        return jsonify({"error": "通報理由を選択または入力してください。"}), 400
    if len(reason) > 100:
        return jsonify({"error": "通報理由は100文字以内にしてください。"}), 400

    created = create_post_report(post_id, user_id, reason)
    if not created:
        return jsonify({"error": "この投稿はすでに通報済みです。"}), 409

    return jsonify({"message": "運営管理者へ通報を送信しました。ご協力ありがとうございます。"}), 201

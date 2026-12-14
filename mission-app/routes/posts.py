import os
import uuid
from flask import Blueprint, request, jsonify, session, current_app
from werkzeug.utils import secure_filename
from PIL import Image
from routes import login_required
from models.post import (
    create_post,
    get_all_posts,
    get_post_by_id,
    delete_post,
    toggle_reaction,
    has_reacted,
    get_posts_by_following,
    save_uploaded_image,
)
from models.mission import get_mission_by_id
from models.follow import get_following_ids

posts_bp = Blueprint("posts", __name__, url_prefix="/posts")

# 画像アップロードを許可する拡張子とMIMEタイプ
ALLOWED_EXTENSIONS = {"png", "jpg", "jpeg", "gif", "webp"}
MIME_TYPES = {
    "png": "image/png",
    "jpg": "image/jpeg",
    "jpeg": "image/jpeg",
    "gif": "image/gif",
    "webp": "image/webp",
}


def allowed_file(filename):
    """ファイルの拡張子が許可リストに含まれるか確認する。"""
    return "." in filename and filename.rsplit(".", 1)[1].lower() in ALLOWED_EXTENSIONS


def is_valid_image(file_storage):
    """ファイルが正当な画像フォーマットかPillowで検証する。"""
    try:
        img = Image.open(file_storage.stream)
        img.verify()
        file_storage.stream.seek(0)
        return True
    except Exception:
        file_storage.stream.seek(0)
        return False


def process_image(file_storage, max_size: int = 1920) -> tuple[bytes, str, str]:
    """画像を安全に処理して返す。
    - EXIF情報（位置情報等）を完全除去
    - ポリグロットファイル対策（再エンコードで元バイナリを破棄）
    - 解像度の上限制限
    - フォーマット検証（JPEG/PNG/GIF/WEBPのみ）

    Returns:
        (image_bytes, content_type, ext) のタプル
    """
    ALLOWED_FORMATS = {"JPEG", "PNG", "GIF", "WEBP"}
    FORMAT_TO_MIME  = {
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
        raise ValueError(f"許可されていない画像フォーマットです: {orig_format}")

    # EXIF の向き情報を反映してから EXIF ごと破棄する
    try:
        from PIL import ImageOps
        img = ImageOps.exif_transpose(img)
    except Exception:
        pass

    # 解像度制限（DoS対策）
    if img.width > max_size or img.height > max_size:
        img.thumbnail((max_size, max_size), Image.LANCZOS)

    # RGBA 等 → RGB 変換（JPEG保存時に必要）
    fmt = orig_format or "JPEG"
    if fmt == "JPEG" and img.mode in ("RGBA", "LA", "P"):
        img = img.convert("RGB")

    # 新規画像として再エンコード（元のバイナリ・EXIFを完全破棄）
    import io
    output = io.BytesIO()
    save_kwargs = {"format": fmt}
    if fmt == "JPEG":
        save_kwargs["quality"] = 85
        save_kwargs["optimize"] = True
    img.save(output, **save_kwargs)
    output.seek(0)

    content_type = FORMAT_TO_MIME[fmt]
    ext          = FORMAT_TO_EXT[fmt]
    return output.read(), content_type, ext


@posts_bp.route("", methods=["GET"])
def list_posts():
    """投稿一覧を返す（フィード画面用）。
    クエリパラメータ:
        filter=following のときはフォロー中のユーザーの投稿のみ返す。
        省略時は全員の投稿を返す。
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
    """達成投稿を作成する。
    multipart/form-data で送信する：
        mission_id: 対象ミッションのID（必須）
        comment:    コメント（任意）
        image:      画像ファイル（任意）
    """
    user_id, err = login_required()
    if err:
        return err

    mission_id = request.form.get("mission_id", type=int)
    comment    = (request.form.get("comment") or "").strip()

    if not mission_id:
        return jsonify({"error": "ミッションIDが必要です。"}), 400

    # ミッションが自分のものか、かつ達成済みかを確認
    mission = get_mission_by_id(mission_id, user_id)
    if mission is None:
        return jsonify({"error": "ミッションが見つかりません。"}), 404
    if not mission["is_completed"]:
        return jsonify({"error": "達成済みのミッションのみ共有できます。"}), 400

    # 画像ファイルの処理
    image_path = None
    if "image" in request.files:
        file = request.files["image"]
        if file and file.filename:
            if not allowed_file(file.filename):
                return jsonify({"error": "不正な画像ファイルです。有効な画像（png, jpg, gif, webp）を指定してください。"}), 400

            try:
                # EXIF除去・再エンコード・解像度制限を適用
                image_bytes, content_type, ext = process_image(file)
            except Exception as e:
                return jsonify({"error": f"画像の処理に失敗しました: {str(e)}"}), 400

            filename = f"{uuid.uuid4().hex}.{ext}"

            # DB にも永続保存（Render 無料プラン等でのディスク消去対策）
            save_uploaded_image(filename, content_type, image_bytes)

            # ローカルディスクにも保存（高速配信・ローカル開発用）
            upload_dir = os.path.join(current_app.root_path, "static", "uploads")
            os.makedirs(upload_dir, exist_ok=True)
            with open(os.path.join(upload_dir, filename), "wb") as f:
                f.write(image_bytes)

            image_path = f"uploads/{filename}"

    post_id = create_post(user_id, mission_id, comment, image_path)
    post    = get_post_by_id(post_id)

    return jsonify(dict(post)), 201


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

    # ディスク上の画像ファイルが存在する場合は削除する
    if deleted_image_path:
        filename   = os.path.basename(deleted_image_path)
        local_path = os.path.join(current_app.root_path, "static", "uploads", filename)
        if os.path.isfile(local_path):
            try:
                os.remove(local_path)
            except OSError:
                pass

    return jsonify({"message": "投稿を削除しました。"}), 200

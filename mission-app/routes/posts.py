import os
import uuid
from flask import Blueprint, request, jsonify, session, current_app
from werkzeug.utils import secure_filename
from PIL import Image
from routes import login_required
from models.post import create_post, get_all_posts, get_post_by_id, toggle_reaction, has_reacted, get_posts_by_following
from models.mission import get_mission_by_id
from models.follow import get_following_ids

posts_bp = Blueprint("posts", __name__, url_prefix="/posts")

# 画像アップロードを許可する拡張子
ALLOWED_EXTENSIONS = {"png", "jpg", "jpeg", "gif", "webp"}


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
            if not allowed_file(file.filename) or not is_valid_image(file):
                return jsonify({"error": "不正な画像ファイルです。有効な画像（png, jpg, gif, webp）を指定してください。"}), 400

            # 拡張子を取り出してUUIDでユニークなファイル名を生成する
            # （日本語ファイル名・重複ファイル名・パストラバーサルを回避）
            ext        = file.filename.rsplit(".", 1)[1].lower()
            filename   = f"{uuid.uuid4().hex}.{ext}"
            upload_dir = os.path.join(current_app.root_path, "static", "uploads")
            os.makedirs(upload_dir, exist_ok=True)
            save_path  = os.path.join(upload_dir, filename)
            file.save(save_path)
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

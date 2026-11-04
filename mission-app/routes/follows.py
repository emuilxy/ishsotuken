from flask import Blueprint, request, jsonify, session
from models.follow import (
    follow_user,
    unfollow_user,
    is_following,
    get_following_list,
    search_users,
)

follows_bp = Blueprint("follows", __name__, url_prefix="/follows")


def login_required():
    """ログイン確認ヘルパー。未ログインなら401レスポンスを返す。"""
    user_id = session.get("user_id")
    if not user_id:
        return None, (jsonify({"error": "ログインが必要です。"}), 401)
    return user_id, None


@follows_bp.route("/search", methods=["GET"])
def search():
    """ユーザー名でユーザーを検索する。
    クエリパラメータ:
        q: 検索キーワード（ユーザー名の部分一致）
    """
    user_id, err = login_required()
    if err:
        return err

    query = (request.args.get("q") or "").strip()
    if not query:
        return jsonify([]), 200

    users = search_users(query, user_id)
    result = []
    for u in users:
        result.append({
            "id":           u["id"],
            "username":     u["username"],
            "is_following": is_following(user_id, u["id"]),
        })

    return jsonify(result), 200


@follows_bp.route("/<int:target_id>", methods=["POST"])
def follow(target_id):
    """指定したユーザーをフォローする。"""
    user_id, err = login_required()
    if err:
        return err

    if user_id == target_id:
        return jsonify({"error": "自分自身をフォローすることはできません。"}), 400

    follow_user(user_id, target_id)
    count = len(get_following_list(user_id))
    return jsonify({"message": "フォローしました。", "following_count": count}), 200


@follows_bp.route("/<int:target_id>", methods=["DELETE"])
def unfollow(target_id):
    """指定したユーザーのフォローを解除する。"""
    user_id, err = login_required()
    if err:
        return err

    unfollow_user(user_id, target_id)
    count = len(get_following_list(user_id))
    return jsonify({"message": "フォロー解除しました。", "following_count": count}), 200


@follows_bp.route("/following", methods=["GET"])
def following():
    """自分がフォロー中のユーザー一覧を返す。"""
    user_id, err = login_required()
    if err:
        return err

    users = get_following_list(user_id)
    return jsonify([dict(u) for u in users]), 200

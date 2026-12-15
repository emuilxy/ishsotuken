from flask import Blueprint, request, jsonify
from routes import login_required
from models.user import get_user_by_id
from models.follow import (
    follow_user,
    unfollow_user,
    get_following_list,
    search_users,
)

follows_bp = Blueprint("follows", __name__, url_prefix="/follows")


@follows_bp.route("/search", methods=["GET"])
def search():
    """ユーザー名でユーザーを検索する（ワイルドカード文字のみの検索を拒否・最大30文字）。"""
    user_id, err = login_required()
    if err:
        return err

    query = (request.args.get("q") or "").strip()
    if not query:
        return jsonify([]), 200

    if len(query) > 30:
        return jsonify({"error": "検索キーワードは30文字以内にしてください。"}), 400

    # ワイルドカード文字 (% / _ / \) のみでの全件列挙を防止
    effective = query.replace("%", "").replace("_", "").replace("\\", "").strip()
    if not effective:
        return jsonify([]), 200

    users = search_users(query, user_id)
    result = [
        {
            "id":           u["id"],
            "username":     u["username"],
            "is_following": bool(u["is_following"]),
        }
        for u in users
    ]
    return jsonify(result), 200


@follows_bp.route("/<int:target_id>", methods=["POST"])
def follow(target_id):
    """指定したユーザーをフォローする。"""
    user_id, err = login_required()
    if err:
        return err

    if user_id == target_id:
        return jsonify({"error": "自分自身をフォローすることはできません。"}), 400

    if get_user_by_id(target_id) is None:
        return jsonify({"error": "対象ユーザーが見つかりません。"}), 404

    follow_user(user_id, target_id)
    count = len(get_following_list(user_id))
    return jsonify({"message": "フォローしました。", "following_count": count}), 200


@follows_bp.route("/<int:target_id>", methods=["DELETE"])
def unfollow(target_id):
    """指定したユーザーのフォローを解除する。"""
    user_id, err = login_required()
    if err:
        return err

    if get_user_by_id(target_id) is None:
        return jsonify({"error": "対象ユーザーが見つかりません。"}), 404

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

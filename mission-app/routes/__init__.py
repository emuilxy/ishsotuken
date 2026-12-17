from flask import jsonify, session
from models.user import get_user_by_id, is_user_admin


def login_required():
    """ログイン確認ヘルパー。未ログインまたはユーザー不在ならセッションを破棄し 401 を返す。"""
    user_id = session.get("user_id")
    if not user_id:
        return None, (jsonify({"error": "ログインが必要です。"}), 401)

    if get_user_by_id(user_id) is None:
        session.clear()
        return None, (jsonify({"error": "ログインが必要です。"}), 401)

    return user_id, None


def admin_required():
    """管理者権限確認ヘルパー。未ログインは 401、一般ユーザーは 403 を返す。"""
    user_id = session.get("user_id")
    if not user_id:
        return None, (jsonify({"error": "ログインが必要です。"}), 401)

    user = get_user_by_id(user_id)
    if user is None:
        session.clear()
        return None, (jsonify({"error": "ログインが必要です。"}), 401)

    if not is_user_admin(user):
        return None, (jsonify({"error": "管理者権限が必要です。"}), 403)

    return user_id, None

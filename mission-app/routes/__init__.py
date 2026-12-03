from flask import jsonify, session
from models.user import get_user_by_id


def login_required():
    """ログイン確認ヘルパー。未ログインまたはユーザー不在ならセッションを破棄し 401 を返す。"""
    user_id = session.get("user_id")
    if not user_id:
        return None, (jsonify({"error": "ログインが必要です。"}), 401)

    if get_user_by_id(user_id) is None:
        session.clear()
        return None, (jsonify({"error": "ログインが必要です。"}), 401)

    return user_id, None

from flask import jsonify, session


def login_required():
    """ログイン確認ヘルパー。未ログインなら (None, (エラーJSON, 401)) を返す。"""
    user_id = session.get("user_id")
    if not user_id:
        return None, (jsonify({"error": "ログインが必要です。"}), 401)
    return user_id, None

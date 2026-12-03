from flask import Blueprint, request, jsonify, session
from models.user import create_user, get_user_by_email, get_user_by_id, verify_password

auth_bp = Blueprint("auth", __name__, url_prefix="/auth")


@auth_bp.route("/register", methods=["POST"])
def register():
    """新規ユーザー登録。
    リクエストボディ（JSON）:
        username: 表示名
        email:    メールアドレス
        password: パスワード（6〜128文字）
    """
    data = request.get_json(silent=True) or {}

    # 入力チェック
    username = (data.get("username") or "").strip()
    email    = (data.get("email")    or "").strip()
    password = (data.get("password") or "").strip()

    if not username or not email or not password:
        return jsonify({"error": "全ての項目を入力してください。"}), 400

    if len(password) < 6:
        return jsonify({"error": "パスワードは6文字以上にしてください。"}), 400

    if len(password) > 128:
        return jsonify({"error": "パスワードは128文字以下にしてください。"}), 400

    # すでに同じメールアドレスが登録されていないか確認
    if get_user_by_email(email):
        return jsonify({"error": "このメールアドレスはすでに使用されています。"}), 409

    user_id = create_user(username, email, password)
    if user_id is None:
        return jsonify({"error": "登録に失敗しました。もう一度お試しください。"}), 500

    # 登録後そのままログイン状態にする
    session["user_id"]  = user_id
    session["username"] = username

    return jsonify({"message": "登録が完了しました。", "user_id": user_id, "username": username}), 201


@auth_bp.route("/login", methods=["POST"])
def login():
    """ログイン。
    リクエストボディ（JSON）:
        email:    メールアドレス
        password: パスワード
    """
    data = request.get_json(silent=True) or {}

    email    = (data.get("email")    or "").strip()
    password = (data.get("password") or "").strip()

    if not email or not password:
        return jsonify({"error": "メールアドレスとパスワードを入力してください。"}), 400

    user = get_user_by_email(email)
    if user is None or not verify_password(user, password):
        return jsonify({"error": "メールアドレスまたはパスワードが正しくありません。"}), 401

    # セッションにユーザー情報を保存
    session["user_id"]  = user["id"]
    session["username"] = user["username"]

    return jsonify({"message": "ログインしました。", "user_id": user["id"], "username": user["username"]}), 200


@auth_bp.route("/logout", methods=["POST"])
def logout():
    """ログアウト。セッションをクリアする。"""
    session.clear()
    return jsonify({"message": "ログアウトしました。"}), 200


@auth_bp.route("/me", methods=["GET"])
def me():
    """現在のログイン状態を返す。フロントエンドの初期化時に使用する。"""
    user_id = session.get("user_id")
    if not user_id:
        return jsonify({"logged_in": False}), 200

    user = get_user_by_id(user_id)
    if user is None:
        session.clear()
        return jsonify({"logged_in": False}), 200

    return jsonify({
        "logged_in": True,
        "user_id":   user["id"],
        "username":  user["username"],
    }), 200

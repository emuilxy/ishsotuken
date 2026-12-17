import os
import re
import time
from flask import Blueprint, request, jsonify, session, current_app
from routes import login_required
from models.user import (
    create_user,
    get_user_by_email,
    get_user_by_id,
    verify_password,
    delete_user_account,
    is_user_admin,
)

auth_bp = Blueprint("auth", __name__, url_prefix="/auth")

_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
_CONTROL_CHAR_RE = re.compile(r"[\x00-\x1f\x7f]")
_WEAK_PASSWORDS = {
    "password", "password123", "12345678", "123456789", "1234567890",
    "11111111", "00000000", "qwertyui", "qwerty123", "abc12345",
}

# アカウント単位のログイン連続失敗ロック（5回連続失敗で5分間ロック）
_ACCOUNT_FAILURES: dict[str, tuple[int, float]] = {}
_MAX_LOGIN_FAILURES = 5
_LOCKOUT_SECONDS = 300


def _is_account_locked(email_key: str) -> bool:
    entry = _ACCOUNT_FAILURES.get(email_key)
    if not entry:
        return False
    fails, locked_until = entry
    if locked_until and time.monotonic() < locked_until:
        return True
    if locked_until and time.monotonic() >= locked_until:
        _ACCOUNT_FAILURES.pop(email_key, None)
    return False


def _record_login_failure(email_key: str):
    now = time.monotonic()
    if len(_ACCOUNT_FAILURES) > 1000:
        expired = [k for k, (_, until) in _ACCOUNT_FAILURES.items() if until and now >= until]
        for k in expired:
            _ACCOUNT_FAILURES.pop(k, None)
        if len(_ACCOUNT_FAILURES) > 1000:
            _ACCOUNT_FAILURES.clear()
    fails, _ = _ACCOUNT_FAILURES.get(email_key, (0, 0.0))
    fails += 1
    locked_until = (now + _LOCKOUT_SECONDS) if fails >= _MAX_LOGIN_FAILURES else 0.0
    _ACCOUNT_FAILURES[email_key] = (fails, locked_until)


@auth_bp.route("/register", methods=["POST"])
def register():
    """新規ユーザー登録。
    - username: 1〜30文字、制御文字禁止
    - email:    小文字正規化・形式検証（最大254文字）
    - password: 8〜128文字、典型的な脆弱パスワードを拒否
    """
    data = request.get_json(silent=True) or {}

    username = (data.get("username") or "").strip()
    email    = (data.get("email")    or "").strip().lower()
    password = (data.get("password") or "").strip()

    if not username or not email or not password:
        return jsonify({"error": "全ての項目を入力してください。"}), 400

    if len(username) > 30 or _CONTROL_CHAR_RE.search(username):
        return jsonify({"error": "ユーザー名は制御文字を含めず30文字以内にしてください。"}), 400

    if len(email) > 254 or not _EMAIL_RE.match(email):
        return jsonify({"error": "有効なメールアドレスを入力してください。"}), 400

    if len(password) < 8:
        return jsonify({"error": "パスワードは8文字以上にしてください。"}), 400

    if len(password) > 128:
        return jsonify({"error": "パスワードは128文字以下にしてください。"}), 400

    if password.lower() in _WEAK_PASSWORDS:
        return jsonify({"error": "推測されやすいパスワードは使用できません。別のパスワードを設定してください。"}), 400

    if get_user_by_email(email):
        return jsonify({"error": "このメールアドレスはすでに使用されています。"}), 409

    user_id = create_user(username, email, password)
    if user_id is None:
        return jsonify({"error": "このメールアドレスはすでに使用されています。"}), 409

    # セッション固定化対策として既存セッションをクリアしてから新規発行
    user = get_user_by_id(user_id)
    is_admin = is_user_admin(user)
    session.clear()
    session.permanent   = True
    session["user_id"]  = user_id
    session["username"] = username

    return jsonify({
        "message":  "登録が完了しました。",
        "user_id":  user_id,
        "username": username,
        "is_admin": is_admin,
    }), 201


@auth_bp.route("/login", methods=["POST"])
def login():
    """ログイン。アカウント単位の連続失敗ロックおよびセッション再初期化を実施。"""
    data = request.get_json(silent=True) or {}

    email    = (data.get("email")    or "").strip().lower()
    password = (data.get("password") or "").strip()

    if not email or not password:
        return jsonify({"error": "メールアドレスとパスワードを入力してください。"}), 400

    if _is_account_locked(email):
        return jsonify({"error": "ログイン失敗が続いたため一時的にロックされています。数分後に再試行してください。"}), 429

    user = get_user_by_email(email)
    if user is None or not verify_password(user, password):
        _record_login_failure(email)
        return jsonify({"error": "メールアドレスまたはパスワードが正しくありません。"}), 401

    _ACCOUNT_FAILURES.pop(email, None)

    # セッション固定化対策
    is_admin = is_user_admin(user)
    session.clear()
    session.permanent   = True
    session["user_id"]  = user["id"]
    session["username"] = user["username"]

    return jsonify({
        "message":  "ログインしました。",
        "user_id":  user["id"],
        "username": user["username"],
        "is_admin": is_admin,
    }), 200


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
        "is_admin":  is_user_admin(user),
    }), 200


@auth_bp.route("/account", methods=["DELETE"])
def delete_account():
    """退会（アカウント・目標・ミッション・投稿・画像の完全削除）。"""
    user_id, err = login_required()
    if err:
        return err

    filenames = delete_user_account(user_id)
    if filenames is None:
        session.clear()
        return jsonify({"error": "ユーザーが見つかりません。"}), 404

    upload_dir = os.path.join(current_app.root_path, "static", "uploads")
    for fname in filenames:
        local_path = os.path.join(upload_dir, fname)
        if os.path.isfile(local_path):
            try:
                os.remove(local_path)
            except OSError:
                pass

    session.clear()
    return jsonify({"message": "アカウントと関連データをすべて削除しました。"}), 200

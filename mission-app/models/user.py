from database import get_db, insert_returning_id, INTEGRITY_ERRORS
from werkzeug.security import generate_password_hash, check_password_hash


def create_user(username, email, password):
    """ユーザーを新規作成する。成功したらuser_idを返す。"""
    password_hash = generate_password_hash(password)
    conn = get_db()
    try:
        user_id = insert_returning_id(
            conn,
            "INSERT INTO users (username, email, password_hash) VALUES (?, ?, ?)",
            (username, email, password_hash),
        )
        conn.commit()
        return user_id
    except INTEGRITY_ERRORS:
        # メールアドレス重複など（PostgreSQL トランザクション状態回復のため rollback）
        conn.rollback()
        return None
    finally:
        conn.close()


def get_user_by_email(email):
    """メールアドレスでユーザーを取得する。見つからなければNoneを返す。"""
    conn = get_db()
    user = conn.execute(
        "SELECT * FROM users WHERE email = ?", (email,)
    ).fetchone()
    conn.close()
    return user


def get_user_by_id(user_id):
    """IDでユーザーを取得する。"""
    conn = get_db()
    user = conn.execute(
        "SELECT * FROM users WHERE id = ?", (user_id,)
    ).fetchone()
    conn.close()
    return user


def verify_password(user, password):
    """パスワードが正しいか確認する。"""
    return check_password_hash(user["password_hash"], password)

import os
from database import get_db, insert_returning_id, INTEGRITY_ERRORS, now_jst_str
from werkzeug.security import generate_password_hash, check_password_hash


def get_configured_admin_emails() -> set[str]:
    """環境変数 ADMIN_EMAILS（カンマ区切り）から管理者メールアドレス集合（小文字）を返す。"""
    raw = os.getenv("ADMIN_EMAILS") or ""
    return {e.strip().lower() for e in raw.split(",") if e.strip()}


def is_user_admin(user) -> bool:
    """ユーザーが管理者権限を持つか判定する（DBのis_admin または ADMIN_EMAILS 一致）。"""
    if user is None:
        return False
    if bool(user["is_admin"]):
        return True
    email = (user["email"] or "").strip().lower()
    if email and email in get_configured_admin_emails():
        conn = get_db()
        conn.execute("UPDATE users SET is_admin = 1 WHERE id = ?", (user["id"],))
        conn.commit()
        conn.close()
        return True
    return False


def set_user_admin(user_id: int, is_admin: bool) -> bool:
    """指定ユーザーの管理者フラグを更新する。"""
    conn = get_db()
    cur = conn.execute(
        "UPDATE users SET is_admin = ? WHERE id = ?",
        (1 if is_admin else 0, user_id),
    )
    conn.commit()
    updated = cur.rowcount > 0
    conn.close()
    return updated


def create_user(username, email, password):
    """ユーザーを新規作成する。メールは小文字正規化して保存し、成功時はuser_idを返す。"""
    normalized_email = email.strip().lower()
    is_admin = 1 if normalized_email in get_configured_admin_emails() else 0
    password_hash = generate_password_hash(password)
    conn = get_db()
    try:
        user_id = insert_returning_id(
            conn,
            "INSERT INTO users (username, email, password_hash, is_admin, created_at) VALUES (?, ?, ?, ?, ?)",
            (username, normalized_email, password_hash, is_admin, now_jst_str()),
        )
        conn.commit()
        return user_id
    except INTEGRITY_ERRORS:
        conn.rollback()
        return None
    finally:
        conn.close()


def get_user_by_email(email):
    """メールアドレス（大文字小文字区別なし）でユーザーを取得する。"""
    normalized_email = (email or "").strip().lower()
    conn = get_db()
    user = conn.execute(
        "SELECT * FROM users WHERE LOWER(email) = ?",
        (normalized_email,),
    ).fetchone()
    conn.close()
    return user


def get_user_by_id(user_id):
    """IDでユーザーを取得する。"""
    conn = get_db()
    user = conn.execute(
        "SELECT * FROM users WHERE id = ?",
        (user_id,),
    ).fetchone()
    conn.close()
    return user


def verify_password(user, password):
    """パスワードが正しいか確認する。"""
    return check_password_hash(user["password_hash"], password)


def delete_user_account(user_id):
    """ユーザーアカウントと関連データを一括削除し、削除対象の画像ファイル名リストを返す。"""
    conn = get_db()
    try:
        rows = conn.execute(
            """
            SELECT DISTINCT p.image_path
            FROM posts p
            LEFT JOIN missions m ON p.mission_id = m.id
            WHERE (p.user_id = ? OR m.user_id = ?) AND p.image_path IS NOT NULL
            """,
            (user_id, user_id),
        ).fetchall()
        filenames = [os.path.basename(r["image_path"]) for r in rows if r["image_path"]]

        for fname in filenames:
            conn.execute("DELETE FROM uploaded_images WHERE filename = ?", (fname,))

        cursor = conn.execute("DELETE FROM users WHERE id = ?", (user_id,))
        conn.commit()
        if cursor.rowcount == 0:
            return None
        return filenames
    finally:
        conn.close()

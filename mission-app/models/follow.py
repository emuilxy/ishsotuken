from database import get_db


def follow_user(follower_id, following_id):
    """フォローする。すでにフォロー済みなら何もしない。"""
    conn = get_db()
    try:
        conn.execute(
            "INSERT INTO follows (follower_id, following_id) VALUES (?, ?)",
            (follower_id, following_id),
        )
        conn.commit()
        return True
    except Exception:
        # UNIQUE制約違反（すでにフォロー済み）
        return False
    finally:
        conn.close()


def unfollow_user(follower_id, following_id):
    """フォローを解除する。"""
    conn = get_db()
    conn.execute(
        "DELETE FROM follows WHERE follower_id = ? AND following_id = ?",
        (follower_id, following_id),
    )
    conn.commit()
    conn.close()


def is_following(follower_id, following_id):
    """フォロー中かどうかを返す。"""
    conn = get_db()
    row = conn.execute(
        "SELECT id FROM follows WHERE follower_id = ? AND following_id = ?",
        (follower_id, following_id),
    ).fetchone()
    conn.close()
    return row is not None


def get_following_ids(user_id):
    """自分がフォローしているユーザーのID一覧を返す。"""
    conn = get_db()
    rows = conn.execute(
        "SELECT following_id FROM follows WHERE follower_id = ?",
        (user_id,),
    ).fetchall()
    conn.close()
    return [r["following_id"] for r in rows]


def get_following_list(user_id):
    """自分がフォローしているユーザーの詳細一覧を返す。"""
    conn = get_db()
    rows = conn.execute(
        """
        SELECT u.id, u.username
        FROM follows f
        JOIN users u ON f.following_id = u.id
        WHERE f.follower_id = ?
        ORDER BY f.created_at DESC
        """,
        (user_id,),
    ).fetchall()
    conn.close()
    return rows


def search_users(query, current_user_id):
    """ユーザー名でユーザーを検索する。自分自身は除外する。"""
    conn = get_db()
    rows = conn.execute(
        """
        SELECT id, username
        FROM users
        WHERE username LIKE ? AND id != ?
        ORDER BY username
        LIMIT 20
        """,
        (f"%{query}%", current_user_id),
    ).fetchall()
    conn.close()
    return rows

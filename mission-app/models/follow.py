from database import get_db, now_jst_str, IS_POSTGRES


def _escape_like(term: str) -> str:
    """SQL LIKE 句のワイルドカード文字 (\\, %, _) をエスケープする。"""
    return term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def follow_user(follower_id, following_id):
    """フォローする。すでにフォロー済みなら冪等に成功扱いとする（UNIQUE違反500防止）。"""
    conn = get_db()
    try:
        sql = (
            "INSERT INTO follows (follower_id, following_id, created_at) VALUES (?, ?, ?) "
            "ON CONFLICT (follower_id, following_id) DO NOTHING"
            if IS_POSTGRES
            else "INSERT OR IGNORE INTO follows (follower_id, following_id, created_at) VALUES (?, ?, ?)"
        )
        cur = conn.execute(sql, (follower_id, following_id, now_jst_str()))
        conn.commit()
        return cur.rowcount > 0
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
    """ユーザー名でユーザーを検索する（ワイルドカードエスケープ適用・自分自身は除外）。
    is_following の判定も 1 クエリで行う。
    """
    escaped = _escape_like(query)
    conn = get_db()
    rows = conn.execute(
        """
        SELECT
            u.id,
            u.username,
            EXISTS(
                SELECT 1 FROM follows f
                WHERE f.follower_id = ? AND f.following_id = u.id
            ) AS is_following
        FROM users u
        WHERE u.username LIKE ? ESCAPE '\\' AND u.id != ?
        ORDER BY u.username
        LIMIT 20
        """,
        (current_user_id, f"%{escaped}%", current_user_id),
    ).fetchall()
    conn.close()
    return rows

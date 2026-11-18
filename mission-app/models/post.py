from database import get_db


def create_post(user_id, mission_id, comment="", image_path=None):
    """達成投稿を作成する。成功したらpost_idを返す。"""
    conn = get_db()
    cursor = conn.execute(
        "INSERT INTO posts (user_id, mission_id, comment, image_path) VALUES (?, ?, ?, ?)",
        (user_id, mission_id, comment, image_path),
    )
    conn.commit()
    post_id = cursor.lastrowid
    conn.close()
    return post_id


def get_all_posts(current_user_id=None):
    """全ユーザーの投稿を新しい順で取得する（フィード画面用）。
    current_user_id を渡すと reacted_by_me も 1 クエリで取得する。
    """
    conn = get_db()
    posts = conn.execute(
        """
        SELECT
            p.*,
            u.username,
            m.content   AS mission_content,
            g.title     AS goal_title,
            (SELECT COUNT(*) FROM reactions r WHERE r.post_id = p.id) AS reaction_count,
            EXISTS(SELECT 1 FROM reactions r WHERE r.post_id = p.id AND r.user_id = ?) AS reacted_by_me
        FROM posts p
        JOIN users    u ON p.user_id    = u.id
        JOIN missions m ON p.mission_id = m.id
        JOIN goals    g ON m.goal_id    = g.id
        ORDER BY p.created_at DESC
        """,
        (current_user_id,),
    ).fetchall()
    conn.close()
    return posts


def get_post_by_id(post_id):
    """IDで投稿を取得する。"""
    conn = get_db()
    post = conn.execute(
        """
        SELECT
            p.*,
            u.username,
            m.content AS mission_content,
            g.title   AS goal_title,
            (SELECT COUNT(*) FROM reactions r WHERE r.post_id = p.id) AS reaction_count
        FROM posts p
        JOIN users    u ON p.user_id    = u.id
        JOIN missions m ON p.mission_id = m.id
        JOIN goals    g ON m.goal_id    = g.id
        WHERE p.id = ?
        """,
        (post_id,),
    ).fetchone()
    conn.close()
    return post


def toggle_reaction(post_id, user_id):
    """リアクションをトグルする。すでにあれば削除、なければ追加（アトミック操作）。"""
    conn = get_db()
    try:
        cursor = conn.cursor()
        cursor.execute(
            "DELETE FROM reactions WHERE post_id = ? AND user_id = ?",
            (post_id, user_id),
        )
        if cursor.rowcount > 0:
            reacted = False
        else:
            cursor.execute(
                "INSERT INTO reactions (post_id, user_id) VALUES (?, ?)",
                (post_id, user_id),
            )
            reacted = True

        cursor.execute(
            "SELECT COUNT(*) FROM reactions WHERE post_id = ?", (post_id,)
        )
        count = cursor.fetchone()[0]
        conn.commit()
        return {"reacted": reacted, "count": count}
    finally:
        conn.close()


def has_reacted(post_id, user_id):
    """ログインユーザーがその投稿にリアクション済みか確認する。"""
    conn = get_db()
    row = conn.execute(
        "SELECT id FROM reactions WHERE post_id = ? AND user_id = ?",
        (post_id, user_id),
    ).fetchone()
    conn.close()
    return row is not None


def get_posts_by_following(user_id, following_ids):
    """フォロー中のユーザー（自分含む）の投稿を新しい順で取得する。"""
    # 自分の投稿も含める
    ids = following_ids + [user_id]
    # SQLite の IN句 用にプレースホルダーを動的に作る
    placeholders = ",".join("?" * len(ids))
    conn = get_db()
    posts = conn.execute(
        f"""
        SELECT
            p.*,
            u.username,
            m.content   AS mission_content,
            g.title     AS goal_title,
            (SELECT COUNT(*) FROM reactions r WHERE r.post_id = p.id) AS reaction_count,
            EXISTS(SELECT 1 FROM reactions r WHERE r.post_id = p.id AND r.user_id = ?) AS reacted_by_me
        FROM posts p
        JOIN users    u ON p.user_id    = u.id
        JOIN missions m ON p.mission_id = m.id
        JOIN goals    g ON m.goal_id    = g.id
        WHERE p.user_id IN ({placeholders})
        ORDER BY p.created_at DESC
        """,
        [user_id] + ids,
    ).fetchall()
    conn.close()
    return posts

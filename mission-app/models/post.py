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


def get_all_posts():
    """全ユーザーの投稿を新しい順で取得する（フィード画面用）。"""
    conn = get_db()
    posts = conn.execute(
        """
        SELECT
            p.*,
            u.username,
            m.content   AS mission_content,
            g.title     AS goal_title,
            (SELECT COUNT(*) FROM reactions r WHERE r.post_id = p.id) AS reaction_count
        FROM posts p
        JOIN users    u ON p.user_id    = u.id
        JOIN missions m ON p.mission_id = m.id
        JOIN goals    g ON m.goal_id    = g.id
        ORDER BY p.created_at DESC
        """,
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
    """リアクションをトグルする。すでにあれば削除、なければ追加。"""
    conn = get_db()
    existing = conn.execute(
        "SELECT id FROM reactions WHERE post_id = ? AND user_id = ?",
        (post_id, user_id),
    ).fetchone()

    if existing:
        conn.execute(
            "DELETE FROM reactions WHERE post_id = ? AND user_id = ?",
            (post_id, user_id),
        )
        reacted = False
    else:
        conn.execute(
            "INSERT INTO reactions (post_id, user_id) VALUES (?, ?)",
            (post_id, user_id),
        )
        reacted = True

    conn.commit()

    # 最新のリアクション数を返す
    count = conn.execute(
        "SELECT COUNT(*) FROM reactions WHERE post_id = ?", (post_id,)
    ).fetchone()[0]
    conn.close()

    return {"reacted": reacted, "count": count}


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
            (SELECT COUNT(*) FROM reactions r WHERE r.post_id = p.id) AS reaction_count
        FROM posts p
        JOIN users    u ON p.user_id    = u.id
        JOIN missions m ON p.mission_id = m.id
        JOIN goals    g ON m.goal_id    = g.id
        WHERE p.user_id IN ({placeholders})
        ORDER BY p.created_at DESC
        """,
        ids,
    ).fetchall()
    conn.close()
    return posts

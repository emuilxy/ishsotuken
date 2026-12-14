from database import get_db, insert_returning_id


def create_post(user_id, mission_id, comment="", image_path=None):
    """達成投稿を作成する。成功したらpost_idを返す。"""
    conn = get_db()
    post_id = insert_returning_id(
        conn,
        "INSERT INTO posts (user_id, mission_id, comment, image_path) VALUES (?, ?, ?, ?)",
        (user_id, mission_id, comment, image_path),
    )
    conn.commit()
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
            "SELECT COUNT(*) AS cnt FROM reactions WHERE post_id = ?", (post_id,)
        )
        count = cursor.fetchone()["cnt"]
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


def save_uploaded_image(filename, content_type, data):
    """アップロードされた画像バイナリをDBに永続保存する。"""
    conn = get_db()
    conn.execute(
        "INSERT INTO uploaded_images (filename, content_type, data) VALUES (?, ?, ?)",
        (filename, content_type, data),
    )
    conn.commit()
    conn.close()


def get_uploaded_image(filename):
    """DBから画像バイナリとContent-Typeを取得する。見つからなければNone。"""
    conn = get_db()
    row = conn.execute(
        "SELECT content_type, data FROM uploaded_images WHERE filename = ?",
        (filename,),
    ).fetchone()
    conn.close()
    if row is None:
        return None
    return row["content_type"], bytes(row["data"])


def delete_post(post_id, user_id):
    """自分の投稿を削除する。画像がある場合は uploaded_images からも削除する。
    成功時は元の image_path (または "") を返し、失敗時は None を返す。
    """
    conn = get_db()
    try:
        row = conn.execute(
            "SELECT id, image_path FROM posts WHERE id = ? AND user_id = ?",
            (post_id, user_id),
        ).fetchone()
        if row is None:
            return None

        image_path = row["image_path"]
        cursor = conn.execute(
            "DELETE FROM posts WHERE id = ? AND user_id = ?",
            (post_id, user_id),
        )
        if cursor.rowcount == 0:
            return None

        if image_path:
            filename = image_path.split("/")[-1]
            conn.execute(
                "DELETE FROM uploaded_images WHERE filename = ?",
                (filename,),
            )

        conn.commit()
        return image_path or ""
    finally:
        conn.close()

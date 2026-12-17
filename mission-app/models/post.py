from database import get_db, insert_returning_id, now_jst_str, today_jst, IS_POSTGRES, INTEGRITY_ERRORS


def has_post_for_mission(mission_id) -> bool:
    """指定ミッションに対してすでに共有投稿が存在するか返す（1ミッション1投稿制約）。"""
    conn = get_db()
    row = conn.execute(
        "SELECT id FROM posts WHERE mission_id = ?",
        (mission_id,),
    ).fetchone()
    conn.close()
    return row is not None


def count_user_posts_today(user_id) -> int:
    """本日（JST）のユーザーの投稿数を返す（容量・スパム保護用）。"""
    today_prefix = today_jst().isoformat()
    conn = get_db()
    row = conn.execute(
        "SELECT COUNT(*) AS cnt FROM posts WHERE user_id = ? AND CAST(created_at AS TEXT) LIKE ?",
        (user_id, f"{today_prefix}%"),
    ).fetchone()
    conn.close()
    return int(row["cnt"]) if row else 0


def get_user_image_bytes_total(user_id) -> int:
    """ユーザーがDB内に保存している画像の総バイト数を返す（総容量クォータ保護用）。"""
    len_fn = "OCTET_LENGTH" if IS_POSTGRES else "LENGTH"
    conn = get_db()
    row = conn.execute(
        f"""
        SELECT COALESCE(SUM({len_fn}(ui.data)), 0) AS total_bytes
        FROM uploaded_images ui
        JOIN posts p ON ui.post_id = p.id
        WHERE p.user_id = ?
        """,
        (user_id,),
    ).fetchone()
    conn.close()
    return int(row["total_bytes"]) if row and row["total_bytes"] is not None else 0


def create_post(user_id, mission_id, comment="", image_path=None):
    """達成投稿を作成する。成功したらpost_idを返す。"""
    return create_post_with_image(user_id, mission_id, comment=comment, image_path=image_path)


def create_post_with_image(
    user_id,
    mission_id,
    comment="",
    image_path=None,
    image_filename=None,
    image_content_type=None,
    image_bytes=None,
):
    """投稿レコードと（画像がある場合は）uploaded_images レコードを単一トランザクションで保存する。
    途中失敗時に孤児画像が DB に残らないよう保証し、post_id FKs で CASCADE 削除も連動させる。
    """
    now_str = now_jst_str()
    conn = get_db()
    try:
        post_id = insert_returning_id(
            conn,
            "INSERT INTO posts (user_id, mission_id, comment, image_path, created_at) VALUES (?, ?, ?, ?, ?)",
            (user_id, mission_id, comment, image_path, now_str),
        )
        if image_filename and image_content_type and image_bytes is not None:
            conn.execute(
                "INSERT INTO uploaded_images (filename, content_type, data, post_id, created_at) VALUES (?, ?, ?, ?, ?)",
                (image_filename, image_content_type, image_bytes, post_id, now_str),
            )
        conn.commit()
        return post_id
    except INTEGRITY_ERRORS:
        conn.rollback()
        return None
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def get_all_posts(current_user_id=None):
    """全ユーザーの投稿を新しい順で取得する（フィード画面用）。
    current_user_id を渡すと reacted_by_me も 1 クエリで取得する。
    """
    conn = get_db()
    posts = conn.execute(
        """
        SELECT
            p.id,
            p.user_id,
            p.mission_id,
            p.comment,
            p.image_path,
            p.created_at,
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
            p.id,
            p.user_id,
            p.mission_id,
            p.comment,
            p.image_path,
            p.created_at,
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
    """リアクションをトグルする。並行リクエスト時も UNIQUE 違反 500 にならないよう安全に処理する。"""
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
            insert_sql = (
                "INSERT INTO reactions (post_id, user_id, created_at) VALUES (?, ?, ?) "
                "ON CONFLICT (post_id, user_id) DO NOTHING"
                if IS_POSTGRES
                else "INSERT OR IGNORE INTO reactions (post_id, user_id, created_at) VALUES (?, ?, ?)"
            )
            cursor.execute(insert_sql, (post_id, user_id, now_jst_str()))
            reacted = True

        cursor.execute(
            "SELECT COUNT(*) AS cnt FROM reactions WHERE post_id = ?",
            (post_id,),
        )
        count = cursor.fetchone()["cnt"]
        conn.commit()
        return {"reacted": reacted, "count": count}
    except Exception:
        conn.rollback()
        raise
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
    ids = following_ids + [user_id]
    placeholders = ",".join("?" * len(ids))
    conn = get_db()
    posts = conn.execute(
        f"""
        SELECT
            p.id,
            p.user_id,
            p.mission_id,
            p.comment,
            p.image_path,
            p.created_at,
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


def save_uploaded_image(filename, content_type, data, post_id=None):
    """アップロードされた画像バイナリをDBに永続保存する。"""
    conn = get_db()
    conn.execute(
        "INSERT INTO uploaded_images (filename, content_type, data, post_id, created_at) VALUES (?, ?, ?, ?, ?)",
        (filename, content_type, data, post_id, now_jst_str()),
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
    """自分の投稿を削除する。画像がある場合は uploaded_images からも確実に削除する。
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
        if image_path:
            filename = image_path.split("/")[-1]
            conn.execute("DELETE FROM uploaded_images WHERE filename = ?", (filename,))

        cursor = conn.execute(
            "DELETE FROM posts WHERE id = ? AND user_id = ?",
            (post_id, user_id),
        )
        if cursor.rowcount == 0:
            conn.rollback()
            return None

        conn.commit()
        return image_path or ""
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def admin_delete_post(post_id):
    """管理者権限で任意の投稿を強制削除する。添付画像も uploaded_images から削除し、image_path を返す。"""
    conn = get_db()
    try:
        row = conn.execute(
            "SELECT id, image_path FROM posts WHERE id = ?",
            (post_id,),
        ).fetchone()
        if row is None:
            return None

        image_path = row["image_path"]
        if image_path:
            filename = image_path.split("/")[-1]
            conn.execute("DELETE FROM uploaded_images WHERE filename = ?", (filename,))

        cursor = conn.execute("DELETE FROM posts WHERE id = ?", (post_id,))
        if cursor.rowcount == 0:
            conn.rollback()
            return None

        conn.commit()
        return image_path or ""
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def create_post_report(post_id: int, reporter_id: int, reason: str) -> bool:
    """投稿に対する通報を登録する。すでに同一ユーザーから未対応(open)の通報がある場合は False を返す。"""
    now_str = now_jst_str()
    conn = get_db()
    try:
        existing = conn.execute(
            "SELECT id, status FROM post_reports WHERE post_id = ? AND reporter_id = ?",
            (post_id, reporter_id),
        ).fetchone()

        if existing is not None:
            if existing["status"] == "open":
                return False
            conn.execute(
                "UPDATE post_reports SET reason = ?, status = 'open', created_at = ? WHERE id = ?",
                (reason, now_str, existing["id"]),
            )
            conn.commit()
            return True

        conn.execute(
            "INSERT INTO post_reports (post_id, reporter_id, reason, status, created_at) VALUES (?, ?, ?, 'open', ?)",
            (post_id, reporter_id, reason, now_str),
        )
        conn.commit()
        return True
    except INTEGRITY_ERRORS:
        conn.rollback()
        return False
    finally:
        conn.close()

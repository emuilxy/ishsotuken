from database import get_db, today_jst, IS_POSTGRES
from models.user import get_configured_admin_emails


def _escape_like(term: str) -> str:
    return term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def get_admin_summary() -> dict:
    """管理画面トップに表示するシステム全体の統計情報を取得する。"""
    today = today_jst().isoformat()
    len_fn = "OCTET_LENGTH" if IS_POSTGRES else "LENGTH"
    conn = get_db()

    users_row = conn.execute(
        "SELECT COUNT(*) AS total, COALESCE(SUM(CASE WHEN is_admin = 1 THEN 1 ELSE 0 END), 0) AS admins FROM users"
    ).fetchone()
    goals_row = conn.execute(
        "SELECT COUNT(*) AS total, COALESCE(SUM(CASE WHEN is_archived = 0 THEN 1 ELSE 0 END), 0) AS active FROM goals"
    ).fetchone()
    completed_row = conn.execute(
        "SELECT COUNT(*) AS cnt FROM missions WHERE is_completed = 1"
    ).fetchone()
    posts_row = conn.execute(
        "SELECT COUNT(*) AS cnt FROM posts"
    ).fetchone()
    reports_row = conn.execute(
        "SELECT COUNT(*) AS cnt FROM post_reports WHERE status = 'open'"
    ).fetchone()
    ai_row = conn.execute(
        "SELECT COALESCE(SUM(gen_count), 0) AS gens, COALESCE(SUM(regen_count), 0) AS regens FROM ai_usage WHERE date = ?",
        (today,),
    ).fetchone()
    img_row = conn.execute(
        f"SELECT COUNT(*) AS cnt, COALESCE(SUM({len_fn}(data)), 0) AS bytes FROM uploaded_images"
    ).fetchone()

    conn.close()
    return {
        "total_users":              int(users_row["total"] or 0),
        "admin_users":              int(users_row["admins"] or 0),
        "total_goals":              int(goals_row["total"] or 0),
        "active_goals":             int(goals_row["active"] or 0),
        "total_completed_missions": int(completed_row["cnt"] or 0),
        "total_posts":              int(posts_row["cnt"] or 0),
        "open_reports_count":       int(reports_row["cnt"] or 0),
        "today_ai_generations":     int(ai_row["gens"] or 0),
        "today_ai_regenerations":   int(ai_row["regens"] or 0),
        "total_images":             int(img_row["cnt"] or 0),
        "total_image_bytes":        int(img_row["bytes"] or 0),
    }


def get_open_reported_posts() -> list[dict]:
    """未対応（status='open'）の通報がある投稿一覧と通報詳細リストを2クエリ（N+1なし）で取得する。"""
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
            u.username AS author_username,
            u.email    AS author_email,
            m.content  AS mission_content,
            g.title    AS goal_title,
            COUNT(pr.id)        AS report_count,
            MAX(pr.created_at)  AS latest_reported_at
        FROM post_reports pr
        JOIN posts    p ON pr.post_id    = p.id
        JOIN users    u ON p.user_id     = u.id
        JOIN missions m ON p.mission_id  = m.id
        JOIN goals    g ON m.goal_id     = g.id
        WHERE pr.status = 'open'
        GROUP BY p.id, p.user_id, p.mission_id, p.comment, p.image_path, p.created_at,
                 u.username, u.email, m.content, g.title
        ORDER BY latest_reported_at DESC
        """
    ).fetchall()

    if not posts:
        conn.close()
        return []

    post_ids = [p["id"] for p in posts]
    placeholders = ",".join("?" * len(post_ids))
    report_rows = conn.execute(
        f"""
        SELECT
            pr.id,
            pr.post_id,
            pr.reason,
            pr.created_at,
            ru.username AS reporter_username
        FROM post_reports pr
        JOIN users ru ON pr.reporter_id = ru.id
        WHERE pr.status = 'open' AND pr.post_id IN ({placeholders})
        ORDER BY pr.created_at DESC
        """,
        post_ids,
    ).fetchall()
    conn.close()

    reports_by_post: dict[int, list[dict]] = {}
    for r in report_rows:
        reports_by_post.setdefault(r["post_id"], []).append({
            "id":                r["id"],
            "reason":            r["reason"],
            "created_at":        r["created_at"],
            "reporter_username": r["reporter_username"],
        })

    result = []
    for p in posts:
        item = dict(p)
        item["report_count"] = int(p["report_count"] or 0)
        item["reports"] = reports_by_post.get(p["id"], [])
        result.append(item)
    return result


def dismiss_reports_for_post(post_id: int) -> int:
    """指定投稿に対する未対応の通報をすべて問題なし（dismissed）としてクローズする。"""
    conn = get_db()
    cur = conn.execute(
        "UPDATE post_reports SET status = 'dismissed' WHERE post_id = ? AND status = 'open'",
        (post_id,),
    )
    conn.commit()
    updated = cur.rowcount
    conn.close()
    return updated


def get_admin_posts(query: str = "") -> list[dict]:
    """管理者向けに全投稿一覧（最大100件・キーワード検索対応）を取得する。"""
    conn = get_db()
    base_sql = """
        SELECT
            p.id,
            p.user_id,
            p.mission_id,
            p.comment,
            p.image_path,
            p.created_at,
            u.username,
            u.email,
            m.content AS mission_content,
            g.title   AS goal_title,
            (SELECT COUNT(*) FROM reactions r WHERE r.post_id = p.id) AS reaction_count,
            (SELECT COUNT(*) FROM post_reports pr WHERE pr.post_id = p.id AND pr.status = 'open') AS open_report_count
        FROM posts p
        JOIN users    u ON p.user_id    = u.id
        JOIN missions m ON p.mission_id = m.id
        JOIN goals    g ON m.goal_id    = g.id
    """
    params = []
    if query:
        like_pat = f"%{_escape_like(query)}%"
        base_sql += """
        WHERE (
            u.username LIKE ? ESCAPE '\\'
            OR COALESCE(p.comment, '') LIKE ? ESCAPE '\\'
            OR m.content LIKE ? ESCAPE '\\'
            OR g.title LIKE ? ESCAPE '\\'
        )
        """
        params = [like_pat, like_pat, like_pat, like_pat]

    base_sql += " ORDER BY p.created_at DESC LIMIT 100"
    rows = conn.execute(base_sql, params).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def get_admin_users(query: str = "") -> list[dict]:
    """管理者向けに全ユーザー一覧（最大100件・ユーザー名/メール検索対応）を取得する。"""
    env_admins = get_configured_admin_emails()
    conn = get_db()
    base_sql = """
        SELECT
            u.id,
            u.username,
            u.email,
            u.is_admin,
            u.created_at,
            (SELECT COUNT(*) FROM goals g WHERE g.user_id = u.id) AS goal_count,
            (SELECT COUNT(*) FROM missions m WHERE m.user_id = u.id AND m.is_completed = 1) AS completed_count,
            (SELECT COUNT(*) FROM posts p WHERE p.user_id = u.id) AS post_count
        FROM users u
    """
    params = []
    if query:
        like_pat = f"%{_escape_like(query)}%"
        base_sql += " WHERE (u.username LIKE ? ESCAPE '\\' OR LOWER(u.email) LIKE ? ESCAPE '\\')"
        params = [like_pat, like_pat.lower()]

    base_sql += " ORDER BY u.is_admin DESC, u.created_at DESC LIMIT 100"
    rows = conn.execute(base_sql, params).fetchall()
    conn.close()

    result = []
    for r in rows:
        email_lower = (r["email"] or "").strip().lower()
        is_env = email_lower in env_admins
        result.append({
            "id":              r["id"],
            "username":        r["username"],
            "email":           r["email"],
            "is_admin":        bool(r["is_admin"]) or is_env,
            "is_env_admin":    is_env,
            "created_at":      r["created_at"],
            "goal_count":      int(r["goal_count"] or 0),
            "completed_count": int(r["completed_count"] or 0),
            "post_count":      int(r["post_count"] or 0),
        })
    return result

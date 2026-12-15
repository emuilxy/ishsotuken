from datetime import timedelta
from database import get_db, insert_returning_id, today_jst, now_jst_str, IS_POSTGRES


def create_mission(goal_id, user_id, content, target_date=None):
    """ミッションを保存する。日付省略時は今日（日本時間）の日付を使う。"""
    if target_date is None:
        target_date = today_jst().isoformat()
    conn = get_db()
    mission_id = insert_returning_id(
        conn,
        "INSERT INTO missions (goal_id, user_id, content, date) VALUES (?, ?, ?, ?)",
        (goal_id, user_id, content, target_date),
    )
    conn.commit()
    conn.close()
    return mission_id


def create_mission_if_absent(goal_id, user_id, content, target_date=None) -> bool:
    """当日のミッションが未登録の場合のみ登録する（並行リクエスト時のUNIQUE違反500防止）。"""
    if target_date is None:
        target_date = today_jst().isoformat()
    conn = get_db()
    sql = (
        "INSERT INTO missions (goal_id, user_id, content, date) VALUES (?, ?, ?, ?) "
        "ON CONFLICT (goal_id, date) DO NOTHING"
        if IS_POSTGRES
        else "INSERT OR IGNORE INTO missions (goal_id, user_id, content, date) VALUES (?, ?, ?, ?)"
    )
    cur = conn.execute(sql, (goal_id, user_id, content, target_date))
    conn.commit()
    inserted = cur.rowcount > 0
    conn.close()
    return inserted


def get_ai_usage_today(user_id) -> dict:
    """本日（JST）のユーザーのAI利用回数（regen_count, gen_count）をDBから取得する。"""
    today = today_jst().isoformat()
    conn = get_db()
    row = conn.execute(
        "SELECT regen_count, gen_count FROM ai_usage WHERE user_id = ? AND date = ?",
        (user_id, today),
    ).fetchone()
    conn.close()
    if not row:
        return {"regen_count": 0, "gen_count": 0}
    return {"regen_count": int(row["regen_count"]), "gen_count": int(row["gen_count"])}


def increment_ai_gen_count(user_id, delta: int = 1):
    """本日のAI生成回数（gen_count）をDBに加算する。"""
    if delta <= 0:
        return
    today = today_jst().isoformat()
    conn = get_db()
    conn.execute(
        """
        INSERT INTO ai_usage (user_id, date, regen_count, gen_count)
        VALUES (?, ?, 0, ?)
        ON CONFLICT (user_id, date)
        DO UPDATE SET gen_count = ai_usage.gen_count + ?
        """,
        (user_id, today, delta, delta),
    )
    conn.commit()
    conn.close()


def replace_today_mission(goal_id, user_id, content):
    """再生成されたミッションで当日未達成ミッションを同一トランザクション内で置換（または新規作成）し、
    同時に ai_usage の regen_count / gen_count をアトミックに加算する。
    すでに達成済みの場合は None を返す。
    """
    today = today_jst().isoformat()
    conn = get_db()
    try:
        row = conn.execute(
            "SELECT id, is_completed FROM missions WHERE goal_id = ? AND user_id = ? AND date = ?",
            (goal_id, user_id, today),
        ).fetchone()

        if row is not None:
            if row["is_completed"]:
                return None
            cur = conn.execute(
                "UPDATE missions SET content = ? WHERE id = ? AND user_id = ? AND is_completed = 0",
                (content, row["id"], user_id),
            )
            if cur.rowcount == 0:
                conn.rollback()
                return None
            mission_id = row["id"]
        else:
            mission_id = insert_returning_id(
                conn,
                "INSERT INTO missions (goal_id, user_id, content, date) VALUES (?, ?, ?, ?)",
                (goal_id, user_id, content, today),
            )

        conn.execute(
            """
            INSERT INTO ai_usage (user_id, date, regen_count, gen_count)
            VALUES (?, ?, 1, 1)
            ON CONFLICT (user_id, date)
            DO UPDATE SET
                regen_count = ai_usage.regen_count + 1,
                gen_count   = ai_usage.gen_count + 1
            """,
            (user_id, today),
        )
        conn.commit()
        return mission_id
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def get_today_missions(user_id):
    """今日のミッションを全目標分まとめて取得する。
    アーカイブされた目標については未達成ミッションを非表示にし、達成済みのみ残す。
    """
    today = today_jst().isoformat()
    conn = get_db()
    missions = conn.execute(
        """
        SELECT m.*, g.title AS goal_title
        FROM missions m
        JOIN goals g ON m.goal_id = g.id
        WHERE m.user_id = ? AND m.date = ? AND (g.is_archived = 0 OR m.is_completed = 1)
        ORDER BY m.id ASC
        """,
        (user_id, today),
    ).fetchall()
    conn.close()
    return missions


def get_mission_by_id(mission_id, user_id):
    """IDでミッションを取得する（所属目標のタイトル・アーカイブ状態を含む）。"""
    conn = get_db()
    mission = conn.execute(
        """
        SELECT m.*, g.title AS goal_title, g.is_archived AS goal_is_archived
        FROM missions m
        JOIN goals g ON m.goal_id = g.id
        WHERE m.id = ? AND m.user_id = ?
        """,
        (mission_id, user_id),
    ).fetchone()
    conn.close()
    return mission


def complete_mission(mission_id, user_id):
    """当日の進行中目標に属する未達成ミッションのみをアトミックに達成済みにする。"""
    today = today_jst().isoformat()
    conn = get_db()
    cursor = conn.execute(
        """
        UPDATE missions
        SET is_completed = 1, completed_at = ?
        WHERE id = ? AND user_id = ? AND is_completed = 0 AND date = ?
          AND EXISTS (SELECT 1 FROM goals g WHERE g.id = missions.goal_id AND g.is_archived = 0)
        """,
        (now_jst_str(), mission_id, user_id, today),
    )
    conn.commit()
    updated = cursor.rowcount > 0
    conn.close()
    return updated


def delete_mission(mission_id, user_id):
    """ミッションを削除する。自分のミッションのみ削除可能。"""
    conn = get_db()
    cursor = conn.execute(
        "DELETE FROM missions WHERE id = ? AND user_id = ?",
        (mission_id, user_id),
    )
    conn.commit()
    deleted = cursor.rowcount > 0
    conn.close()
    return deleted


def update_mission_content(mission_id, user_id, content):
    """当日の進行中目標に属する未達成ミッション文を手動編集で更新する。"""
    today = today_jst().isoformat()
    conn = get_db()
    cursor = conn.execute(
        """
        UPDATE missions
        SET content = ?
        WHERE id = ? AND user_id = ? AND is_completed = 0 AND date = ?
          AND EXISTS (SELECT 1 FROM goals g WHERE g.id = missions.goal_id AND g.is_archived = 0)
        """,
        (content, mission_id, user_id, today),
    )
    conn.commit()
    updated = cursor.rowcount > 0
    conn.close()
    return updated


def get_completed_missions(user_id):
    """達成済みミッションを新しい順で取得する（履歴・カレンダー画面用）。
    共有済みか否か（has_post）および目標アーカイブ状態も1クエリで返す。
    """
    conn = get_db()
    missions = conn.execute(
        """
        SELECT
            m.*,
            g.title AS goal_title,
            g.is_archived AS goal_is_archived,
            EXISTS(SELECT 1 FROM posts p WHERE p.mission_id = m.id) AS has_post
        FROM missions m
        JOIN goals g ON m.goal_id = g.id
        WHERE m.user_id = ? AND m.is_completed = 1
        ORDER BY m.completed_at DESC
        """,
        (user_id,),
    ).fetchall()
    conn.close()
    return missions


def mission_exists_today(goal_id, user_id):
    """今日の日付でそのgoalのミッションがすでに存在するか確認する。"""
    today = today_jst().isoformat()
    conn = get_db()
    row = conn.execute(
        "SELECT id FROM missions WHERE goal_id = ? AND user_id = ? AND date = ?",
        (goal_id, user_id, today),
    ).fetchone()
    conn.close()
    return row is not None


def get_streak(user_id):
    """連続達成日数（streak）を計算して返す。
    今日または昨日（日本時間）から遡って、途切れずに1件以上達成している日数を数える（直近400日上限）。
    """
    conn = get_db()
    rows = conn.execute(
        """
        SELECT DISTINCT DATE(completed_at) AS day
        FROM missions
        WHERE user_id = ? AND is_completed = 1 AND completed_at IS NOT NULL
        ORDER BY day DESC
        LIMIT 400
        """,
        (user_id,),
    ).fetchall()
    conn.close()

    if not rows:
        return 0

    achieved_days = {str(row["day"]) for row in rows if row["day"] is not None}
    today     = today_jst()
    yesterday = today - timedelta(days=1)

    start = today if today.isoformat() in achieved_days else (
            yesterday if yesterday.isoformat() in achieved_days else None)
    if start is None:
        return 0

    streak = 0
    current = start
    while current.isoformat() in achieved_days:
        streak  += 1
        current -= timedelta(days=1)

    return streak


def get_recent_missions_by_goal(goal_id, user_id, limit=5):
    """指定した目標における直近のミッション履歴（新しい順）を返す。"""
    conn = get_db()
    rows = conn.execute(
        """
        SELECT content, date, is_completed
        FROM missions
        WHERE goal_id = ? AND user_id = ?
        ORDER BY date DESC, id DESC
        LIMIT ?
        """,
        (goal_id, user_id, limit),
    ).fetchall()
    conn.close()
    return rows

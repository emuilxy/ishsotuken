from datetime import timedelta
from database import get_db, insert_returning_id, today_jst, now_jst_str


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
    """IDでミッションを取得する。自分のミッションかどうかもチェックする。"""
    conn = get_db()
    mission = conn.execute(
        "SELECT * FROM missions WHERE id = ? AND user_id = ?",
        (mission_id, user_id),
    ).fetchone()
    conn.close()
    return mission


def complete_mission(mission_id, user_id):
    """ミッションを達成済みにする。未達成の場合のみアトミックに更新する。"""
    conn = get_db()
    cursor = conn.execute(
        """
        UPDATE missions
        SET is_completed = 1, completed_at = ?
        WHERE id = ? AND user_id = ? AND is_completed = 0
        """,
        (now_jst_str(), mission_id, user_id),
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
    """未達成のミッション文を手動編集で更新する。"""
    conn = get_db()
    cursor = conn.execute(
        """
        UPDATE missions
        SET content = ?
        WHERE id = ? AND user_id = ? AND is_completed = 0
        """,
        (content, mission_id, user_id),
    )
    conn.commit()
    updated = cursor.rowcount > 0
    conn.close()
    return updated


def get_completed_missions(user_id):
    """達成済みミッションを新しい順で取得する（履歴画面用）。"""
    conn = get_db()
    missions = conn.execute(
        """
        SELECT m.*, g.title AS goal_title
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

    今日または昨日（日本時間）から遡って、1日も途切れずに1件以上達成している日数を数える。
    """
    conn = get_db()

    # 達成済みミッションの日付一覧を降順で取得
    rows = conn.execute(
        """
        SELECT DISTINCT DATE(completed_at) AS day
        FROM missions
        WHERE user_id = ? AND is_completed = 1
        ORDER BY day DESC
        """,
        (user_id,),
    ).fetchall()
    conn.close()

    if not rows:
        return 0

    achieved_days = {str(row["day"]) for row in rows if row["day"] is not None}
    today     = today_jst()
    yesterday = today - timedelta(days=1)

    # 今日か昨日に達成がなければ streak は 0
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


def get_regenerate_count_today(user_id) -> int:
    """今日（日本時間）のミッション再生成回数を返す。
    再生成は「削除されたミッション」の数で計測する。
    削除されたミッションの代わりに、今日生成されたミッションの総数 - 目標数 で計算する。
    シンプルな実装として、今日生成されたミッション件数 - 現在存在するミッション件数を使う。
    """
    today = today_jst().isoformat()
    conn  = get_db()
    # 今日存在するミッション数（目標数と同じはず）
    existing = conn.execute(
        "SELECT COUNT(*) AS cnt FROM missions WHERE user_id = ? AND date = ?",
        (user_id, today),
    ).fetchone()["cnt"]

    # 今日の再生成回数を専用カウンタテーブルで管理（シンプルにセッションで代替）
    # ここでは簡易実装としてFlaskセッションを使う（routes側で処理）
    conn.close()
    return 0  # セッションベースのカウントはroutes側で管理

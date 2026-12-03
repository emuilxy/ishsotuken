from database import get_db, insert_returning_id


def create_goal(user_id, title, description=""):
    """目標を新規作成する。成功したらgoal_idを返す。"""
    conn = get_db()
    goal_id = insert_returning_id(
        conn,
        "INSERT INTO goals (user_id, title, description) VALUES (?, ?, ?)",
        (user_id, title, description),
    )
    conn.commit()
    conn.close()
    return goal_id


def get_goals_by_user(user_id):
    """ユーザーの全目標を新しい順で取得する。"""
    conn = get_db()
    goals = conn.execute(
        "SELECT * FROM goals WHERE user_id = ? ORDER BY created_at DESC",
        (user_id,),
    ).fetchall()
    conn.close()
    return goals


def get_goal_by_id(goal_id, user_id):
    """IDで目標を取得する。自分の目標かどうかもチェックする。"""
    conn = get_db()
    goal = conn.execute(
        "SELECT * FROM goals WHERE id = ? AND user_id = ?",
        (goal_id, user_id),
    ).fetchone()
    conn.close()
    return goal


def delete_goal(goal_id, user_id):
    """目標を削除する。ON DELETE CASCADEで関連ミッションも自動削除される。"""
    conn = get_db()
    conn.execute(
        "DELETE FROM goals WHERE id = ? AND user_id = ?",
        (goal_id, user_id),
    )
    conn.commit()
    conn.close()

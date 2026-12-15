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


def get_goals_by_user(user_id, include_archived=True):
    """ユーザーの目標を新しい順で取得する。include_archived=False なら進行中のみ返す。"""
    conn = get_db()
    if include_archived:
        goals = conn.execute(
            "SELECT * FROM goals WHERE user_id = ? ORDER BY is_archived ASC, created_at DESC",
            (user_id,),
        ).fetchall()
    else:
        goals = conn.execute(
            "SELECT * FROM goals WHERE user_id = ? AND is_archived = 0 ORDER BY created_at DESC",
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


def update_goal(goal_id, user_id, title, description=""):
    """目標のタイトルと詳細を更新する。"""
    conn = get_db()
    cursor = conn.execute(
        "UPDATE goals SET title = ?, description = ? WHERE id = ? AND user_id = ?",
        (title, description, goal_id, user_id),
    )
    conn.commit()
    updated = cursor.rowcount > 0
    conn.close()
    return updated


def set_goal_archived(goal_id, user_id, is_archived):
    """目標のアーカイブ状態（0: 進行中, 1: アーカイブ済み）を更新する。"""
    conn = get_db()
    cursor = conn.execute(
        "UPDATE goals SET is_archived = ? WHERE id = ? AND user_id = ?",
        (1 if is_archived else 0, goal_id, user_id),
    )
    conn.commit()
    updated = cursor.rowcount > 0
    conn.close()
    return updated


def delete_goal(goal_id, user_id):
    """目標を削除する。ON DELETE CASCADEで関連ミッションも自動削除される。"""
    conn = get_db()
    conn.execute(
        "DELETE FROM goals WHERE id = ? AND user_id = ?",
        (goal_id, user_id),
    )
    conn.commit()
    conn.close()

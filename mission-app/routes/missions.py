from flask import Blueprint, jsonify, session
from models.mission import (
    get_today_missions,
    get_mission_by_id,
    complete_mission,
    get_completed_missions,
    get_streak,
    mission_exists_today,
    create_mission,
)
from models.goal import get_goal_by_id
from ai_service import generate_mission

missions_bp = Blueprint("missions", __name__, url_prefix="/missions")


def login_required():
    """ログイン確認ヘルパー。未ログインなら401レスポンスを返す。"""
    user_id = session.get("user_id")
    if not user_id:
        return None, (jsonify({"error": "ログインが必要です。"}), 401)
    return user_id, None


@missions_bp.route("/today", methods=["GET"])
def today():
    """今日の全ミッションを返す（ホーム画面用）。"""
    user_id, err = login_required()
    if err:
        return err

    missions = get_today_missions(user_id)
    return jsonify([dict(m) for m in missions]), 200


@missions_bp.route("/<int:mission_id>/complete", methods=["POST"])
def complete(mission_id):
    """ミッションを達成済みにする。"""
    user_id, err = login_required()
    if err:
        return err

    mission = get_mission_by_id(mission_id, user_id)
    if mission is None:
        return jsonify({"error": "ミッションが見つかりません。"}), 404

    if mission["is_completed"]:
        return jsonify({"error": "すでに達成済みです。"}), 409

    complete_mission(mission_id, user_id)

    # 達成後のstreakも一緒に返す
    streak = get_streak(user_id)
    return jsonify({"message": "ミッションを達成しました！", "streak": streak}), 200


@missions_bp.route("/history", methods=["GET"])
def history():
    """達成済みミッションの一覧とstreakを返す（履歴画面用）。"""
    user_id, err = login_required()
    if err:
        return err

    missions = get_completed_missions(user_id)
    streak   = get_streak(user_id)
    return jsonify({"missions": [dict(m) for m in missions], "streak": streak}), 200


@missions_bp.route("/<int:goal_id>/regenerate", methods=["POST"])
def regenerate(goal_id):
    """指定した目標の今日のミッションをAIで再生成する。
    すでに達成済みの場合は再生成できない。
    """
    user_id, err = login_required()
    if err:
        return err

    goal = get_goal_by_id(goal_id, user_id)
    if goal is None:
        return jsonify({"error": "目標が見つかりません。"}), 404

    # 今日分のミッションを取得して達成済みかチェック
    from models.mission import get_today_missions
    today_missions = get_today_missions(user_id)
    existing = next((m for m in today_missions if m["goal_id"] == goal_id), None)

    if existing and existing["is_completed"]:
        return jsonify({"error": "達成済みのミッションは再生成できません。"}), 400

    # 既存の未達成ミッションを削除して新しく生成する
    if existing:
        from database import get_db
        conn = get_db()
        conn.execute("DELETE FROM missions WHERE id = ?", (existing["id"],))
        conn.commit()
        conn.close()

    content    = generate_mission(goal["title"], goal["description"] or "")
    mission_id = create_mission(goal_id, user_id, content)

    return jsonify({
        "message":    "ミッションを再生成しました。",
        "mission_id": mission_id,
        "content":    content,
    }), 200

import os
from flask import Blueprint, request, jsonify, current_app
from routes import login_required
from database import close_db
from models.goal import (
    create_goal,
    count_active_goals,
    get_goals_by_user,
    get_goal_by_id,
    update_goal,
    set_goal_archived,
    delete_goal,
)
from models.mission import (
    create_mission,
    get_ai_usage_today,
    increment_ai_gen_count,
)
from ai_service import generate_mission

goals_bp = Blueprint("goals", __name__, url_prefix="/goals")

MAX_ACTIVE_GOALS = 10
DAILY_AI_GEN_LIMIT = 30


@goals_bp.route("", methods=["GET"])
def list_goals():
    """ログインユーザーの目標一覧を返す。"""
    user_id, err = login_required()
    if err:
        return err

    goals = get_goals_by_user(user_id)
    return jsonify([dict(g) for g in goals]), 200


@goals_bp.route("", methods=["POST"])
def add_goal():
    """目標を新規登録する。登録後、今日のミッションをAIで生成して保存する。"""
    user_id, err = login_required()
    if err:
        return err

    data = request.get_json(silent=True) or {}
    title       = (data.get("title")       or "").strip()
    description = (data.get("description") or "").strip()

    if not title:
        return jsonify({"error": "目標のタイトルを入力してください。"}), 400
    if len(title) > 50:
        return jsonify({"error": "目標タイトルは50文字以内にしてください。"}), 400
    if len(description) > 200:
        return jsonify({"error": "詳細は200文字以内にしてください。"}), 400

    if count_active_goals(user_id) >= MAX_ACTIVE_GOALS:
        return jsonify({
            "error": f"進行中の目標は最大{MAX_ACTIVE_GOALS}件までです。既存の目標を休止・完了してから追加してください。"
        }), 400

    usage = get_ai_usage_today(user_id)
    if usage["gen_count"] >= DAILY_AI_GEN_LIMIT:
        return jsonify({"error": "本日のAI生成上限に達しました。明日またお試しください。"}), 429

    goal_id = create_goal(user_id, title, description)
    close_db()  # AI呼び出し前にDB接続を解放（idle in transaction 防止）

    mission_content = generate_mission(title, description)
    mission_id = create_mission(goal_id, user_id, mission_content)
    increment_ai_gen_count(user_id, 1)

    return jsonify({
        "message":    "目標を登録しました。",
        "goal_id":    goal_id,
        "mission_id": mission_id,
        "mission":    mission_content,
    }), 201


@goals_bp.route("/<int:goal_id>", methods=["PUT"])
def edit_goal(goal_id):
    """目標のタイトル・詳細を更新する。"""
    user_id, err = login_required()
    if err:
        return err

    goal = get_goal_by_id(goal_id, user_id)
    if goal is None:
        return jsonify({"error": "目標が見つかりません。"}), 404

    data = request.get_json(silent=True) or {}
    title       = (data.get("title")       or "").strip()
    description = (data.get("description") or "").strip()

    if not title:
        return jsonify({"error": "目標のタイトルを入力してください。"}), 400
    if len(title) > 50:
        return jsonify({"error": "目標タイトルは50文字以内にしてください。"}), 400
    if len(description) > 200:
        return jsonify({"error": "詳細は200文字以内にしてください。"}), 400

    update_goal(goal_id, user_id, title, description)
    return jsonify({
        "message":     "目標を更新しました。",
        "goal_id":     goal_id,
        "title":       title,
        "description": description,
    }), 200


@goals_bp.route("/<int:goal_id>/archive", methods=["POST"])
def toggle_archive(goal_id):
    """目標のアーカイブ（完了・休止）状態を切り替える。
    再開（is_archived=0）時は進行中目標の上限（MAX_ACTIVE_GOALS）も検証する。
    """
    user_id, err = login_required()
    if err:
        return err

    goal = get_goal_by_id(goal_id, user_id)
    if goal is None:
        return jsonify({"error": "目標が見つかりません。"}), 404

    data = request.get_json(silent=True) or {}
    if "is_archived" in data:
        new_state = 1 if data["is_archived"] else 0
    else:
        new_state = 0 if goal["is_archived"] else 1

    if new_state == 0 and goal["is_archived"] != 0:
        if count_active_goals(user_id) >= MAX_ACTIVE_GOALS:
            return jsonify({
                "error": f"進行中の目標は最大{MAX_ACTIVE_GOALS}件までです。他の目標を休止してから再開してください。"
            }), 400

    set_goal_archived(goal_id, user_id, new_state)
    msg = "目標をアーカイブしました。達成記録は履歴に残ります。" if new_state else "目標を再開しました！"
    return jsonify({"message": msg, "is_archived": new_state}), 200


@goals_bp.route("/<int:goal_id>", methods=["DELETE"])
def remove_goal(goal_id):
    """目標を削除する。関連するミッション・投稿・DB画像・ディスク画像も連動削除する。"""
    user_id, err = login_required()
    if err:
        return err

    goal = get_goal_by_id(goal_id, user_id)
    if goal is None:
        return jsonify({"error": "目標が見つかりません。"}), 404

    filenames = delete_goal(goal_id, user_id)
    upload_dir = os.path.join(current_app.root_path, "static", "uploads")
    for fname in filenames:
        local_path = os.path.join(upload_dir, fname)
        if os.path.isfile(local_path):
            try:
                os.remove(local_path)
            except OSError:
                pass

    return jsonify({"message": "目標を削除しました。"}), 200

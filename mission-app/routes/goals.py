from flask import Blueprint, request, jsonify, session
from routes import login_required
from models.goal import (
    create_goal,
    get_goals_by_user,
    get_goal_by_id,
    update_goal,
    set_goal_archived,
    delete_goal,
)
from models.mission import mission_exists_today, create_mission
from ai_service import generate_mission

goals_bp = Blueprint("goals", __name__, url_prefix="/goals")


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
    """目標を新規登録する。登録後、今日のミッションをAIで生成して保存する。
    リクエストボディ（JSON）:
        title:       目標タイトル（必須）
        description: 詳細説明（任意）
    """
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

    goal_id = create_goal(user_id, title, description)

    # 登録直後に今日のミッションをAI生成する
    mission_content = generate_mission(title, description)
    mission_id = create_mission(goal_id, user_id, mission_content)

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
    リクエストボディに is_archived (bool / 0 or 1) を指定するか、省略時はトグルする。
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

    set_goal_archived(goal_id, user_id, new_state)
    msg = "目標をアーカイブしました。達成記録は履歴に残ります。" if new_state else "目標を再開しました！"
    return jsonify({"message": msg, "is_archived": new_state}), 200


@goals_bp.route("/<int:goal_id>", methods=["DELETE"])
def remove_goal(goal_id):
    """目標を削除する。関連するミッション・投稿もDBのCASCADEで自動削除される。"""
    user_id, err = login_required()
    if err:
        return err

    goal = get_goal_by_id(goal_id, user_id)
    if goal is None:
        return jsonify({"error": "目標が見つかりません。"}), 404

    delete_goal(goal_id, user_id)
    return jsonify({"message": "目標を削除しました。"}), 200

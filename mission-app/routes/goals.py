from flask import Blueprint, request, jsonify, session
from models.goal import create_goal, get_goals_by_user, get_goal_by_id, delete_goal
from models.mission import mission_exists_today, create_mission
from ai_service import generate_mission

goals_bp = Blueprint("goals", __name__, url_prefix="/goals")


def login_required():
    """ログイン確認ヘルパー。未ログインなら401レスポンスを返す。"""
    user_id = session.get("user_id")
    if not user_id:
        return None, (jsonify({"error": "ログインが必要です。"}), 401)
    return user_id, None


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

    data = request.get_json()
    title       = (data.get("title")       or "").strip()
    description = (data.get("description") or "").strip()

    if not title:
        return jsonify({"error": "目標のタイトルを入力してください。"}), 400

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

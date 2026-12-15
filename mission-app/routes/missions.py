from concurrent.futures import ThreadPoolExecutor
from flask import Blueprint, jsonify, session, request
from routes import login_required
from database import INTEGRITY_ERRORS, get_db, today_jst
from models.mission import (
    get_today_missions,
    get_mission_by_id,
    complete_mission,
    delete_mission,
    update_mission_content,
    get_completed_missions,
    get_streak,
    get_recent_missions_by_goal,
    mission_exists_today,
    create_mission,
)
from models.goal import get_goal_by_id, get_goals_by_user
from ai_service import generate_mission

missions_bp = Blueprint("missions", __name__, url_prefix="/missions")

# 1ユーザー1日あたりの再生成上限回数
_REGENERATE_LIMIT = 3


@missions_bp.route("/today", methods=["GET"])
def today():
    """今日の全ミッションを返す（ホーム画面用）。
    登録されている目標のうち、今日分のミッションがまだないものがあれば自動生成する。
    """
    user_id, err = login_required()
    if err:
        return err

    # 今日のミッションを取得
    today_missions = get_today_missions(user_id)
    existing_goal_ids = {m["goal_id"] for m in today_missions}

    # 進行中の目標のみ取得し、今日分が未生成の目標があれば直近履歴を参照して自動生成
    user_goals = get_goals_by_user(user_id, include_archived=False)
    missing_goals = [g for g in user_goals if g["id"] not in existing_goal_ids]
    new_generated = False

    if missing_goals:
        # 各目標の直近履歴を先にメインスレッドで取得（DB接続共有のため）
        tasks = [
            (g, get_recent_missions_by_goal(g["id"], user_id, limit=5))
            for g in missing_goals
        ]
        if len(tasks) == 1:
            g, recent = tasks[0]
            generated_pairs = [(g, generate_mission(g["title"], g["description"] or "", recent_missions=recent))]
        else:
            # 複数目標がある場合は並列に AI 生成して待ち時間を短縮
            with ThreadPoolExecutor(max_workers=min(4, len(tasks))) as executor:
                futures = [
                    (g, executor.submit(generate_mission, g["title"], g["description"] or "", recent))
                    for g, recent in tasks
                ]
                generated_pairs = [(g, f.result()) for g, f in futures]

        for goal, content in generated_pairs:
            try:
                create_mission(goal["id"], user_id, content)
                new_generated = True
            except INTEGRITY_ERRORS:
                # 並行リクエストにより既に今日分が作成されていた場合はスキップ
                get_db().rollback()

    # 新規生成があった場合は最新の一覧を再取得
    if new_generated:
        today_missions = get_today_missions(user_id)

    streak = get_streak(user_id)
    return jsonify({"missions": [dict(m) for m in today_missions], "streak": streak}), 200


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

    success = complete_mission(mission_id, user_id)
    if not success:
        return jsonify({"error": "すでに達成済みか、更新に失敗しました。"}), 409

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

    # レート制限チェック（1日3回まで、セッションで管理）
    from database import today_jst
    today_str   = today_jst().isoformat()
    regen_key   = f"regen_{today_str}"
    regen_count = session.get(regen_key, 0)
    if regen_count >= _REGENERATE_LIMIT:
        return jsonify({"error": f"再生成は1日{_REGENERATE_LIMIT}回までです。明日また試してください。"}), 429

    # リクエストから難易度指定を受け取る（"normal" または "easy"）
    data = request.get_json(silent=True) or {}
    difficulty = data.get("difficulty", "normal")
    if difficulty not in ("normal", "easy"):
        difficulty = "normal"

    # 重複回避のため削除前に直近履歴（却下する案も含む）を取得しておく
    recent = get_recent_missions_by_goal(goal_id, user_id, limit=5)

    # 既存の未達成ミッションを削除して新しく生成する
    if existing:
        delete_mission(existing["id"], user_id)

    content    = generate_mission(
        goal["title"],
        goal["description"] or "",
        recent_missions=recent,
        difficulty=difficulty,
    )
    mission_id = create_mission(goal_id, user_id, content)

    # 再生成カウントをセッションに記録
    session[regen_key] = regen_count + 1
    session.modified   = True

    return jsonify({
        "message":    "より簡単なミッションに変更しました！" if difficulty == "easy" else "ミッションを再生成しました。",
        "mission_id": mission_id,
        "content":    content,
        "regen_remaining": _REGENERATE_LIMIT - (regen_count + 1),
    }), 200


@missions_bp.route("/<int:mission_id>", methods=["PUT"])
def edit_mission(mission_id):
    """未達成ミッションの内容を手動で編集する。"""
    user_id, err = login_required()
    if err:
        return err

    mission = get_mission_by_id(mission_id, user_id)
    if mission is None:
        return jsonify({"error": "ミッションが見つかりません。"}), 404
    if mission["is_completed"]:
        return jsonify({"error": "達成済みのミッションは編集できません。"}), 400

    data = request.get_json(silent=True) or {}
    content = (data.get("content") or "").strip()
    if not content:
        return jsonify({"error": "ミッション内容を入力してください。"}), 400
    if len(content) > 100:
        return jsonify({"error": "ミッションは100文字以内にしてください。"}), 400

    update_mission_content(mission_id, user_id, content)
    return jsonify({"message": "ミッションを更新しました。", "content": content}), 200

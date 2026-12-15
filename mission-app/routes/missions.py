import threading
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FuturesTimeoutError
from flask import Blueprint, jsonify, request
from routes import login_required
from database import close_db, today_jst
from models.mission import (
    get_today_missions,
    get_mission_by_id,
    complete_mission,
    update_mission_content,
    get_completed_missions,
    get_streak,
    get_recent_missions_by_goal,
    create_mission_if_absent,
    get_ai_usage_today,
    increment_ai_gen_count,
    replace_today_mission,
)
from models.goal import get_goal_by_id, get_goals_by_user
from ai_service import generate_mission

missions_bp = Blueprint("missions", __name__, url_prefix="/missions")

# 1ユーザー1日あたりの再生成上限回数および総AI生成上限（DB ai_usage テーブルで永続管理）
_REGENERATE_LIMIT = 3
_DAILY_AI_GEN_LIMIT = 30

# 同一ユーザーの複数タブ同時アクセスによるAI二重呼び出しを防ぐユーザー単位ロック
_TODAY_LOCKS_GUARD = threading.Lock()
_USER_TODAY_LOCKS: dict[int, threading.Lock] = {}


def _get_user_today_lock(user_id: int) -> threading.Lock:
    with _TODAY_LOCKS_GUARD:
        if len(_USER_TODAY_LOCKS) > 2000:
            _USER_TODAY_LOCKS.clear()
        lock = _USER_TODAY_LOCKS.get(user_id)
        if lock is None:
            lock = threading.Lock()
            _USER_TODAY_LOCKS[user_id] = lock
        return lock


@missions_bp.route("/today", methods=["GET"])
def today():
    """今日の全ミッションを返す（ホーム画面用）。
    進行中（is_archived=0）の目標のうち今日分が未生成のものがあれば自動生成する。
    """
    user_id, err = login_required()
    if err:
        return err

    # トップレベルブラウザ遷移（外部リンク踏ませ等）では副作用（AI生成・INSERT）を起こさない
    allow_auto_gen = request.headers.get("Sec-Fetch-Mode") != "navigate"

    with _get_user_today_lock(user_id):
        today_missions = get_today_missions(user_id)
        existing_goal_ids = {m["goal_id"] for m in today_missions}

        user_goals = get_goals_by_user(user_id, include_archived=False)
        missing_goals = [g for g in user_goals if g["id"] not in existing_goal_ids] if allow_auto_gen else []
        new_generated = False

        if missing_goals:
            usage = get_ai_usage_today(user_id)
            remaining_quota = max(0, _DAILY_AI_GEN_LIMIT - usage["gen_count"])

            # メインスレッドで先に全履歴を取得してから DB 接続を一旦解放（idle in transaction 防止）
            tasks = [
                (dict(g), [dict(r) for r in get_recent_missions_by_goal(g["id"], user_id, limit=5)])
                for g in missing_goals
            ]
            close_db()

            ai_tasks = tasks[:remaining_quota]
            fallback_tasks = tasks[remaining_quota:]

            generated_pairs = []
            if len(ai_tasks) == 1:
                g, recent = ai_tasks[0]
                generated_pairs.append(
                    (g, generate_mission(g["title"], g["description"] or "", recent_missions=recent))
                )
            elif len(ai_tasks) > 1:
                # 複数目標がある場合は並列生成し、全体デッドライン超過時は wait=False で非拘束解放
                executor = ThreadPoolExecutor(max_workers=min(4, len(ai_tasks)))
                try:
                    futures = [
                        (g, executor.submit(generate_mission, g["title"], g["description"] or "", recent))
                        for g, recent in ai_tasks
                    ]
                    for g, fut in futures:
                        try:
                            content = fut.result(timeout=13.0)
                        except (FuturesTimeoutError, Exception):
                            content = f"「{g['title']}」に向けて、今日できることを1つ実行してみよう。"
                        generated_pairs.append((g, content))
                finally:
                    executor.shutdown(wait=False, cancel_futures=True)

            for g, _ in fallback_tasks:
                generated_pairs.append(
                    (g, f"「{g['title']}」に向けて、今日できることを1つ実行してみよう。")
                )

            ai_inserted = 0
            for idx, (goal, content) in enumerate(generated_pairs):
                if create_mission_if_absent(goal["id"], user_id, content):
                    new_generated = True
                    if idx < len(ai_tasks):
                        ai_inserted += 1

            if ai_inserted > 0:
                increment_ai_gen_count(user_id, ai_inserted)

        if new_generated:
            today_missions = get_today_missions(user_id)

    streak = get_streak(user_id)
    return jsonify({"missions": [dict(m) for m in today_missions], "streak": streak}), 200


@missions_bp.route("/<int:mission_id>/complete", methods=["POST"])
def complete(mission_id):
    """当日の進行中目標のミッションを達成済みにする。"""
    user_id, err = login_required()
    if err:
        return err

    mission = get_mission_by_id(mission_id, user_id)
    if mission is None:
        return jsonify({"error": "ミッションが見つかりません。"}), 404

    if mission["is_completed"]:
        return jsonify({"error": "すでに達成済みです。"}), 409

    if mission["goal_is_archived"] or str(mission["date"]) != today_jst().isoformat():
        return jsonify({"error": "過去の日付または休止中の目標のミッションは達成操作できません。"}), 400

    success = complete_mission(mission_id, user_id)
    if not success:
        return jsonify({"error": "すでに達成済みか、更新に失敗しました。"}), 409

    streak = get_streak(user_id)
    return jsonify({"message": "ミッションを達成しました！", "streak": streak}), 200


@missions_bp.route("/history", methods=["GET"])
def history():
    """達成済みミッションの一覧とstreakを返す（履歴・カレンダー画面用）。"""
    user_id, err = login_required()
    if err:
        return err

    missions = get_completed_missions(user_id)
    streak   = get_streak(user_id)
    serialized = []
    for m in missions:
        item = dict(m)
        item["has_post"] = bool(m["has_post"])
        serialized.append(item)
    return jsonify({"missions": serialized, "streak": streak}), 200


@missions_bp.route("/<int:goal_id>/regenerate", methods=["POST"])
def regenerate(goal_id):
    """指定した進行中目標の今日のミッションをAIで再生成（通常案 / 簡単モード）する。
    AI生成成功後に単一トランザクションで既存未達成ミッションを更新し、DBのai_usageを加算する。
    """
    user_id, err = login_required()
    if err:
        return err

    goal = get_goal_by_id(goal_id, user_id)
    if goal is None:
        return jsonify({"error": "目標が見つかりません。"}), 404

    if goal["is_archived"]:
        return jsonify({"error": "休止・完了済みの目標のミッションは再生成できません。"}), 400

    today_missions = get_today_missions(user_id)
    existing = next((m for m in today_missions if m["goal_id"] == goal_id), None)

    if existing and existing["is_completed"]:
        return jsonify({"error": "達成済みのミッションは再生成できません。"}), 400

    usage = get_ai_usage_today(user_id)
    if usage["regen_count"] >= _REGENERATE_LIMIT:
        return jsonify({"error": f"再生成は1日{_REGENERATE_LIMIT}回までです。明日また試してください。"}), 429
    if usage["gen_count"] >= _DAILY_AI_GEN_LIMIT:
        return jsonify({"error": "本日のAI生成上限に達しました。明日またお試しください。"}), 429

    data = request.get_json(silent=True) or {}
    difficulty = data.get("difficulty", "normal")
    if difficulty not in ("normal", "easy"):
        difficulty = "normal"

    recent = [dict(r) for r in get_recent_missions_by_goal(goal_id, user_id, limit=5)]
    goal_title = goal["title"]
    goal_desc  = goal["description"] or ""
    # AI呼び出し前にDB接続を解放（idle in transaction 防止）
    close_db()

    content = generate_mission(
        goal_title,
        goal_desc,
        recent_missions=recent,
        difficulty=difficulty,
    )

    mission_id = replace_today_mission(goal_id, user_id, content)
    if mission_id is None:
        return jsonify({"error": "達成済みのミッションは再生成できません。"}), 400

    return jsonify({
        "message":         "より簡単なミッションに変更しました！" if difficulty == "easy" else "ミッションを再生成しました。",
        "mission_id":      mission_id,
        "content":         content,
        "regen_remaining": max(0, _REGENERATE_LIMIT - (usage["regen_count"] + 1)),
    }), 200


@missions_bp.route("/<int:mission_id>", methods=["PUT"])
def edit_mission(mission_id):
    """当日の進行中目標に属する未達成ミッションの内容を手動で編集する。"""
    user_id, err = login_required()
    if err:
        return err

    mission = get_mission_by_id(mission_id, user_id)
    if mission is None:
        return jsonify({"error": "ミッションが見つかりません。"}), 404
    if mission["is_completed"]:
        return jsonify({"error": "達成済みのミッションは編集できません。"}), 400
    if mission["goal_is_archived"] or str(mission["date"]) != today_jst().isoformat():
        return jsonify({"error": "過去の日付または休止中の目標のミッションは編集できません。"}), 400

    data = request.get_json(silent=True) or {}
    content = (data.get("content") or "").strip()
    if not content:
        return jsonify({"error": "ミッション内容を入力してください。"}), 400
    if len(content) > 100:
        return jsonify({"error": "ミッションは100文字以内にしてください。"}), 400

    updated = update_mission_content(mission_id, user_id, content)
    if not updated:
        return jsonify({"error": "ミッションの更新に失敗しました。"}), 400
    return jsonify({"message": "ミッションを更新しました。", "content": content}), 200

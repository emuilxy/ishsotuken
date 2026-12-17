import os
from flask import Blueprint, request, jsonify, current_app
from routes import admin_required
from models.admin import (
    get_admin_summary,
    get_open_reported_posts,
    dismiss_reports_for_post,
    get_admin_posts,
    get_admin_users,
)
from models.post import get_post_by_id, admin_delete_post
from models.user import (
    get_user_by_id,
    get_configured_admin_emails,
    set_user_admin,
    delete_user_account,
)

admin_bp = Blueprint("admin", __name__, url_prefix="/admin")


def _clean_search_query(raw: str) -> tuple[str | None, tuple | None]:
    q = (raw or "").strip()
    if len(q) > 50:
        return None, (jsonify({"error": "検索キーワードは50文字以内にしてください。"}), 400)
    if q and not q.replace("%", "").replace("_", "").replace("\\", "").strip():
        return "", None
    return q, None


@admin_bp.route("/summary", methods=["GET"])
def summary():
    """システム全体の統計情報を返す（管理者専用）。"""
    _, err = admin_required()
    if err:
        return err
    return jsonify(get_admin_summary()), 200


@admin_bp.route("/reports", methods=["GET"])
def list_reports():
    """未対応の通報がある投稿一覧を返す（管理者専用）。"""
    _, err = admin_required()
    if err:
        return err
    return jsonify(get_open_reported_posts()), 200


@admin_bp.route("/posts/<int:post_id>/dismiss-reports", methods=["POST"])
def dismiss_reports(post_id):
    """指定投稿に対する未対応の通報を「問題なし（却下）」としてクローズする。"""
    _, err = admin_required()
    if err:
        return err

    if get_post_by_id(post_id) is None:
        return jsonify({"error": "投稿が見つかりません。"}), 404

    dismissed = dismiss_reports_for_post(post_id)
    return jsonify({
        "message": "通報を確認済み（問題なし）にしました。",
        "dismissed_count": dismissed,
    }), 200


@admin_bp.route("/posts", methods=["GET"])
def list_all_posts():
    """全ユーザーの投稿一覧を返す（管理者専用・検索対応）。"""
    _, err = admin_required()
    if err:
        return err

    q, q_err = _clean_search_query(request.args.get("q"))
    if q_err:
        return q_err
    return jsonify(get_admin_posts(q)), 200


@admin_bp.route("/posts/<int:post_id>", methods=["DELETE"])
def force_delete_post(post_id):
    """不適切な投稿および添付画像を管理者権限で強制削除する。"""
    _, err = admin_required()
    if err:
        return err

    deleted_image_path = admin_delete_post(post_id)
    if deleted_image_path is None:
        return jsonify({"error": "投稿が見つかりません。"}), 404

    if deleted_image_path:
        fname = os.path.basename(deleted_image_path)
        local_path = os.path.join(current_app.root_path, "static", "uploads", fname)
        if os.path.isfile(local_path):
            try:
                os.remove(local_path)
            except OSError:
                pass

    return jsonify({"message": "管理者権限で投稿を削除しました。"}), 200


@admin_bp.route("/users", methods=["GET"])
def list_all_users():
    """全ユーザー一覧と活動件数を返す（管理者専用・検索対応）。"""
    _, err = admin_required()
    if err:
        return err

    q, q_err = _clean_search_query(request.args.get("q"))
    if q_err:
        return q_err
    return jsonify(get_admin_users(q)), 200


@admin_bp.route("/users/<int:target_user_id>/toggle-admin", methods=["POST"])
def toggle_user_admin(target_user_id):
    """対象ユーザーの管理者権限を付与・解除する。"""
    admin_id, err = admin_required()
    if err:
        return err

    if target_user_id == admin_id:
        return jsonify({"error": "自分自身の管理者権限は変更できません。"}), 400

    target = get_user_by_id(target_user_id)
    if target is None:
        return jsonify({"error": "ユーザーが見つかりません。"}), 404

    target_email = (target["email"] or "").strip().lower()
    if target_email in get_configured_admin_emails():
        return jsonify({"error": "環境変数 ADMIN_EMAILS で固定指定されている管理者は解除できません。"}), 400

    new_state = not bool(target["is_admin"])
    set_user_admin(target_user_id, new_state)
    msg = f"「{target['username']}」に管理者権限を付与しました。" if new_state else f"「{target['username']}」の管理者権限を解除しました。"
    return jsonify({"message": msg, "is_admin": new_state}), 200


@admin_bp.route("/users/<int:target_user_id>", methods=["DELETE"])
def force_delete_user(target_user_id):
    """問題のあるユーザーアカウントおよび全関連データ・画像を強制削除する。"""
    admin_id, err = admin_required()
    if err:
        return err

    if target_user_id == admin_id:
        return jsonify({"error": "管理画面から自分自身を削除することはできません。"}), 400

    target = get_user_by_id(target_user_id)
    if target is None:
        return jsonify({"error": "ユーザーが見つかりません。"}), 404

    target_email = (target["email"] or "").strip().lower()
    if target_email in get_configured_admin_emails():
        return jsonify({"error": "環境変数 ADMIN_EMAILS で指定されている管理者は削除できません。"}), 400

    filenames = delete_user_account(target_user_id)
    if filenames is None:
        return jsonify({"error": "ユーザーが見つかりません。"}), 404

    upload_dir = os.path.join(current_app.root_path, "static", "uploads")
    for fname in filenames:
        local_path = os.path.join(upload_dir, fname)
        if os.path.isfile(local_path):
            try:
                os.remove(local_path)
            except OSError:
                pass

    return jsonify({"message": f"ユーザー「{target['username']}」と関連データを削除しました。"}), 200

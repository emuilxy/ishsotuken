import os
import re
from datetime import timedelta
from urllib.parse import urlparse
from flask import Flask, send_from_directory, Response, abort, request, jsonify, session
from flask_limiter import Limiter
from flask_limiter.util import get_remote_address
from werkzeug.middleware.proxy_fix import ProxyFix
from dotenv import load_dotenv
from database import init_db, close_db
from models.post import get_uploaded_image
from routes.auth import auth_bp
from routes.goals import goals_bp
from routes.missions import missions_bp
from routes.posts import posts_bp
from routes.follows import follows_bp
from routes.admin import admin_bp

load_dotenv()

# アップロード画像の厳格なファイル名検証（UUID4 32桁hex + 許可拡張子のみ）
_UPLOAD_FILENAME_RE = re.compile(r"^[0-9a-f]{32}\.(jpg|png|gif|webp)$")
_ALLOWED_IMAGE_MIMES = {"image/jpeg", "image/png", "image/gif", "image/webp"}


def _is_production() -> bool:
    """本番環境（APP_ENV=production / FLASK_ENV=production / Render上）か判定する。"""
    return (
        os.getenv("APP_ENV") == "production"
        or os.getenv("FLASK_ENV") == "production"
        or bool(os.getenv("RENDER"))
    )


def _client_ip() -> str:
    """Cloudflare + Render 等の多段プロキシ環境でも実クライアントIPを取得する。"""
    if _is_production():
        cf_ip = (request.headers.get("CF-Connecting-IP") or "").strip()
        if cf_ip:
            return cf_ip
        xff = (request.headers.get("X-Forwarded-For") or "").split(",")[0].strip()
        if xff:
            return xff
    return get_remote_address() or "127.0.0.1"


def _is_same_origin(origin: str, is_prod: bool) -> bool:
    """Cloudflare + Render 等の多段リバースプロキシ背後で内部スキームが http に見える場合でも、
    Origin ヘッダのホスト名が自ホストと一致（かつ本番では https）であれば正当な同一オリジンと判定する。
    """
    try:
        parsed = urlparse(origin)
    except ValueError:
        return False
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        return False
    if is_prod and parsed.scheme != "https":
        return False

    req_host = (request.host or "").split(":")[0].strip().lower()
    fwd_host = (request.headers.get("X-Forwarded-Host") or "").split(",")[0].split(":")[0].strip().lower()
    allowed_hosts = {h for h in (req_host, fwd_host) if h}
    if allowed_hosts & {"localhost", "127.0.0.1"}:
        allowed_hosts |= {"localhost", "127.0.0.1"}

    return parsed.hostname.lower() in allowed_hosts


def _user_or_ip_key() -> str:
    """認証済みユーザーは user_id 単位、未認証時はクライアントIP単位でレート制限する。
    共有NAT環境（教室・企業ネットワーク）での誤ブロックを防止する。
    """
    uid = session.get("user_id")
    return f"user:{uid}" if uid else f"ip:{_client_ip()}"


limiter = Limiter(
    key_func=_user_or_ip_key,
    default_limits=[],
    storage_uri=os.getenv("RATELIMIT_STORAGE_URI", "memory://"),
)


def create_app():
    """Flaskアプリを生成して返すファクトリ関数。"""
    app = Flask(__name__, static_folder="static", static_url_path="/static")

    # Render 等の1段リバースプロキシ背後で HTTPS / クライアントIP を正しく解釈する
    app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1, x_prefix=1)

    is_prod = _is_production()
    secret_key = os.getenv("SECRET_KEY")
    if is_prod and (not secret_key or secret_key == "dev-secret-key-please-change"):
        raise RuntimeError("本番環境では環境変数 SECRET_KEY の設定が必須です。")
    app.secret_key = secret_key or "dev-secret-key-please-change"

    # Cookie およびセッション有効期限のセキュリティ設定
    app.config["SESSION_COOKIE_HTTPONLY"] = True
    app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
    app.config["SESSION_COOKIE_SECURE"] = is_prod
    app.config["PERMANENT_SESSION_LIFETIME"] = timedelta(days=7)

    # アップロードファイルの最大リクエストサイズ: 8MB
    app.config["MAX_CONTENT_LENGTH"] = 8 * 1024 * 1024

    # Blueprint 登録
    app.register_blueprint(auth_bp)
    app.register_blueprint(goals_bp)
    app.register_blueprint(missions_bp)
    app.register_blueprint(posts_bp)
    app.register_blueprint(follows_bp)
    app.register_blueprint(admin_bp)

    # Limiter 初期化とエンドポイント別レート制限
    limiter.init_app(app)

    # 未認証系（総当たり・スパム登録防止）：実クライアントIP単位
    app.view_functions["auth.login"] = limiter.limit(
        "10 per minute; 30 per hour", key_func=_client_ip
    )(app.view_functions["auth.login"])
    app.view_functions["auth.register"] = limiter.limit(
        "5 per minute; 20 per hour", key_func=_client_ip
    )(app.view_functions["auth.register"])

    # AI生成・画像投稿系：認証ユーザー単位（user_id）
    app.view_functions["goals.add_goal"] = limiter.limit("3 per minute; 20 per day")(
        app.view_functions["goals.add_goal"]
    )
    app.view_functions["missions.regenerate"] = limiter.limit("2 per minute; 10 per day")(
        app.view_functions["missions.regenerate"]
    )
    app.view_functions["posts.create"] = limiter.limit("5 per minute; 30 per day")(
        app.view_functions["posts.create"]
    )
    app.view_functions["posts.report_post"] = limiter.limit("10 per minute; 30 per day")(
        app.view_functions["posts.report_post"]
    )

    # その他すべての変更系エンドポイントおよびAI自動生成を伴う /missions/today に基本レート制限（60回/分）を適用
    for endpoint in (
        "auth.logout",
        "auth.delete_account",
        "goals.edit_goal",
        "goals.toggle_archive",
        "goals.remove_goal",
        "missions.today",
        "missions.complete",
        "missions.edit_mission",
        "posts.react",
        "posts.remove_post",
        "follows.follow",
        "follows.unfollow",
        "admin.dismiss_reports",
        "admin.force_delete_post",
        "admin.toggle_user_admin",
        "admin.force_delete_user",
    ):
        if endpoint in app.view_functions:
            app.view_functions[endpoint] = limiter.limit("60 per minute")(
                app.view_functions[endpoint]
            )

    with app.app_context():
        init_db()

    app.teardown_appcontext(close_db)

    # CSRF・クロスサイト遷移対策：Sec-Fetch-Site / X-Requested-With / Origin 検証
    @app.before_request
    def csrf_check():
        if request.path.startswith("/static") or request.path in ("/", "/sw.js"):
            return None
        # ブラウザのクロスサイトからのAPI呼び出し・トップレベルGET遷移を遮断
        if request.headers.get("Sec-Fetch-Site") == "cross-site":
            return jsonify({"error": "クロスサイトからのリクエストは許可されていません。"}), 403
        if request.method in ("GET", "HEAD", "OPTIONS"):
            return None
        if request.headers.get("X-Requested-With") != "XMLHttpRequest":
            return jsonify({"error": "不正なリクエストです。"}), 403
        origin = request.headers.get("Origin")
        if origin and not _is_same_origin(origin, is_prod):
            return jsonify({"error": "不正なオリジンからのリクエストです。"}), 403

    # 共通JSONエラーハンドラ（HTMLレスポンスの混入・内部スタック漏えい防止）
    @app.errorhandler(400)
    def bad_request_handler(e):
        return jsonify({"error": "不正なリクエストです。"}), 400

    @app.errorhandler(404)
    def not_found_handler(e):
        if request.path.startswith("/static/"):
            return Response("Not Found", status=404, mimetype="text/plain")
        return jsonify({"error": "指定されたリソースが見つかりません。"}), 404

    @app.errorhandler(405)
    def method_not_allowed_handler(e):
        return jsonify({"error": "許可されていないHTTPメソッドです。"}), 405

    @app.errorhandler(413)
    def payload_too_large_handler(e):
        return jsonify({"error": "アップロードサイズが大きすぎます（上限8MB）。"}), 413

    @app.errorhandler(429)
    def ratelimit_handler(e):
        return jsonify({"error": "リクエストが多すぎます。しばらく待ってから再試行してください。"}), 429

    @app.errorhandler(500)
    def internal_error_handler(e):
        return jsonify({"error": "サーバー内部エラーが発生しました。時間をおいて再試行してください。"}), 500

    # セキュリティレスポンスヘッダおよびAPIキャッシュ抑止
    @app.after_request
    def set_security_headers(response):
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"]        = "DENY"
        response.headers["Referrer-Policy"]        = "strict-origin-when-cross-origin"
        response.headers["Permissions-Policy"]     = "camera=(), microphone=(), geolocation=()"
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; "
            "script-src 'self'; "
            "style-src 'self' 'unsafe-inline'; "
            "img-src 'self' data: blob:; "
            "connect-src 'self'; "
            "frame-ancestors 'none'; "
            "base-uri 'self'; "
            "form-action 'self';"
        )
        if is_prod or request.is_secure:
            response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"

        if not request.path.startswith("/static") and request.path not in ("/", "/sw.js"):
            response.headers["Cache-Control"] = "no-store"

        return response

    @app.route("/")
    def index():
        return send_from_directory(app.static_folder, "index.html")

    @app.route("/sw.js")
    def service_worker():
        return send_from_directory(app.static_folder, "sw.js")

    @app.route("/static/uploads/<path:filename>")
    def serve_uploaded_image(filename):
        # パストラバーサル・不正キー防止：32桁UUID4 + 許可拡張子のみ受け付ける
        if not _UPLOAD_FILENAME_RE.fullmatch(filename):
            abort(404)

        upload_dir = os.path.join(app.root_path, "static", "uploads")
        local_path = os.path.join(upload_dir, filename)
        if os.path.isfile(local_path):
            return send_from_directory(upload_dir, filename)

        img = get_uploaded_image(filename)
        if img is not None:
            content_type, data = img
            safe_mime = content_type if content_type in _ALLOWED_IMAGE_MIMES else "application/octet-stream"
            return Response(data, mimetype=safe_mime)

        abort(404)

    return app


app = create_app()

if __name__ == "__main__":
    debug_mode = os.getenv("FLASK_DEBUG", "0") in ("1", "true", "True") and not _is_production()
    bind_host = os.getenv("FLASK_HOST", "127.0.0.1")
    bind_port = int(os.getenv("PORT", 5000))
    app.run(debug=debug_mode, host=bind_host, port=bind_port)

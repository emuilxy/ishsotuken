import os
from flask import Flask, send_from_directory, Response, abort, request, jsonify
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

load_dotenv()

# レート制限（IPアドレス単位）
limiter = Limiter(
    key_func=get_remote_address,
    default_limits=[],          # デフォルトは制限なし（個別に設定）
    storage_uri="memory://",    # 開発環境はメモリ、本番はRedis等に変更可
)


def create_app():
    """Flaskアプリを生成して返すファクトリ関数。"""
    app = Flask(__name__, static_folder="static", static_url_path="/static")

    # Render 等のリバースプロキシ背後で HTTPS / ホスト情報を正しく取得するため ProxyFix を適用
    app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1, x_prefix=1)

    # セッション暗号化キー（.env の SECRET_KEY を使う。未設定時は開発用の仮キー）
    app.secret_key = os.getenv("SECRET_KEY", "dev-secret-key-please-change")

    # Cookie セキュリティ設定
    app.config["SESSION_COOKIE_HTTPONLY"] = True
    app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
    app.config["SESSION_COOKIE_SECURE"] = (
        os.getenv("APP_ENV") == "production" or os.getenv("FLASK_ENV") == "production"
    )

    # アップロードファイルの最大サイズ: 8MB
    app.config["MAX_CONTENT_LENGTH"] = 8 * 1024 * 1024

    # Blueprint を登録する
    app.register_blueprint(auth_bp)
    app.register_blueprint(goals_bp)
    app.register_blueprint(missions_bp)
    app.register_blueprint(posts_bp)
    app.register_blueprint(follows_bp)

    # Limiter をアプリに紐付ける
    limiter.init_app(app)

    # エンドポイント別のレート制限（閲覧用の GET や達成・削除等は制限しない）
    # ログイン・新規登録：総当たり攻撃・スパム登録対策
    app.view_functions["auth.login"] = limiter.limit("10 per minute; 30 per hour")(
        app.view_functions["auth.login"]
    )
    app.view_functions["auth.register"] = limiter.limit("5 per minute; 20 per hour")(
        app.view_functions["auth.register"]
    )
    # 目標登録（AI生成を伴う POST のみ）：1分3回・1日20回
    app.view_functions["goals.add_goal"] = limiter.limit("3 per minute; 20 per day")(
        app.view_functions["goals.add_goal"]
    )
    # ミッション再生成（AI生成を伴う POST のみ）：1分2回・1日10回
    app.view_functions["missions.regenerate"] = limiter.limit("2 per minute; 10 per day")(
        app.view_functions["missions.regenerate"]
    )

    # データベースのテーブルを初期化する（存在しなければ作成）
    with app.app_context():
        init_db()

    # リクエスト終了時に共有DB接続を閉じる
    app.teardown_appcontext(close_db)

    # API リクエストに X-Requested-With ヘッダがあるか検証（CSRF対策）
    # /auth/* と静的ファイルは除外する
    @app.before_request
    def csrf_check():
        if request.path.startswith("/static") or request.path in ("/", "/sw.js"):
            return None
        if request.method in ("GET", "HEAD", "OPTIONS"):
            return None
        # POSTなどの変更系リクエストにカスタムヘッダを要求する
        if request.headers.get("X-Requested-With") != "XMLHttpRequest":
            return jsonify({"error": "不正なリクエストです。"}), 403

    # レート制限超過時はJSONでエラーを返す
    @app.errorhandler(429)
    def ratelimit_handler(e):
        return jsonify({"error": "リクエストが多すぎます。しばらく待ってから再試行してください。"}), 429

    # セキュリティヘッダを全レスポンスに付与する
    @app.after_request
    def set_security_headers(response):
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"]        = "DENY"
        response.headers["Referrer-Policy"]        = "strict-origin-when-cross-origin"
        # 画像・JS・CSSのみ自オリジンから読み込み許可
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; "
            "script-src 'self'; "
            "style-src 'self' 'unsafe-inline'; "
            "img-src 'self' data: blob:; "
            "connect-src 'self';"
        )
        return response

    # ルート URL でフロントエンドの index.html を返す
    @app.route("/")
    def index():
        return send_from_directory(app.static_folder, "index.html")

    # PWA の Service Worker はルート直下で配信する必要がある
    @app.route("/sw.js")
    def service_worker():
        return send_from_directory(app.static_folder, "sw.js")

    # アップロード画像の配信（ディスク上にない場合は DB から復元配信）
    @app.route("/static/uploads/<filename>")
    def serve_uploaded_image(filename):
        upload_dir = os.path.join(app.root_path, "static", "uploads")
        local_path = os.path.join(upload_dir, filename)
        if os.path.isfile(local_path):
            return send_from_directory(upload_dir, filename)

        img = get_uploaded_image(filename)
        if img is not None:
            content_type, data = img
            return Response(data, mimetype=content_type)

        abort(404)

    return app


app = create_app()

# このファイルを直接実行したとき（python app.py）にサーバーを起動する
if __name__ == "__main__":
    debug_mode = os.getenv("FLASK_DEBUG", "0") in ("1", "true", "True")
    bind_host = os.getenv("FLASK_HOST", "127.0.0.1")
    bind_port = int(os.getenv("PORT", 5000))
    app.run(debug=debug_mode, host=bind_host, port=bind_port)

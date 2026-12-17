import os
import sqlite3
import time
from datetime import date, datetime
from decimal import Decimal
from zoneinfo import ZoneInfo
from flask import g, has_app_context

try:
    import psycopg
    from psycopg.rows import dict_row
except ImportError:
    psycopg = None
    dict_row = None

JST = ZoneInfo("Asia/Tokyo")

# データベース接続URL（環境変数 DATABASE_URL があれば PostgreSQL、なければローカル SQLite を使用）
_raw_database_url = (os.getenv("DATABASE_URL") or "").strip()
if _raw_database_url.startswith("postgres://"):
    _raw_database_url = "postgresql://" + _raw_database_url[len("postgres://"):]

DATABASE_URL = _raw_database_url
IS_POSTGRES = bool(DATABASE_URL)

# SQLite ファイルパス（ローカル開発用。環境変数 DB_PATH があれば優先）
DB_PATH = os.getenv("DB_PATH", os.path.join(os.path.dirname(__file__), "missions.db"))

# 一意制約違反などを捕捉するための共通例外タプル
if psycopg is not None:
    INTEGRITY_ERRORS = (sqlite3.IntegrityError, psycopg.IntegrityError)
else:
    INTEGRITY_ERRORS = (sqlite3.IntegrityError,)


def today_jst() -> date:
    """日本時間 (Asia/Tokyo) における本日の日付オブジェクトを返す。"""
    return datetime.now(JST).date()


def now_jst_str() -> str:
    """日本時間 (Asia/Tokyo) の現在日時を 'YYYY-MM-DD HH:MM:SS' 形式で返す。"""
    return datetime.now(JST).strftime("%Y-%m-%d %H:%M:%S")


def _normalize_row(row):
    """DBから返された1行を dict 互換に正規化し、date/datetime を文字列に変換する。"""
    if row is None:
        return None
    if isinstance(row, sqlite3.Row):
        return row
    normalized = {}
    for k, v in row.items():
        if isinstance(v, datetime):
            normalized[k] = v.strftime("%Y-%m-%d %H:%M:%S")
        elif isinstance(v, date):
            normalized[k] = v.isoformat()
        elif isinstance(v, Decimal):
            normalized[k] = int(v) if v == int(v) else float(v)
        else:
            normalized[k] = v
    return normalized


class _PostgresCursorWrapper:
    """sqlite3.Cursor と互換性のあるインターフェースを提供するラッパー。"""

    def __init__(self, cursor):
        self._cursor = cursor

    @property
    def rowcount(self):
        return self._cursor.rowcount

    def execute(self, sql, params=()):
        pg_sql = sql.replace("?", "%s")
        self._cursor.execute(pg_sql, params)
        return self

    def fetchone(self):
        return _normalize_row(self._cursor.fetchone())

    def fetchall(self):
        return [_normalize_row(r) for r in self._cursor.fetchall()]


class _PostgresConnectionWrapper:
    """sqlite3.Connection と互換性のあるインターフェースを提供するラッパー。"""

    def __init__(self, conn):
        self._conn = conn

    def cursor(self):
        return _PostgresCursorWrapper(self._conn.cursor())

    def execute(self, sql, params=()):
        cur = self.cursor()
        cur.execute(sql, params)
        return cur

    def commit(self):
        self._conn.commit()

    def rollback(self):
        self._conn.rollback()

    def close(self):
        self._conn.close()


class _RequestScopedConnection:
    """リクエスト内で DB コネクションを再利用するプロキシ。
    モデル関数の conn.close() を無視し、リクエスト終了時 (close_db) に1度だけ閉じる。
    """

    def __init__(self, real_conn):
        self._real_conn = real_conn

    def cursor(self):
        return self._real_conn.cursor()

    def execute(self, sql, params=()):
        return self._real_conn.execute(sql, params)

    def commit(self):
        self._real_conn.commit()

    def rollback(self):
        self._real_conn.rollback()

    def close(self):
        pass

    def real_close(self):
        self._real_conn.close()


def _create_raw_connection():
    """生の DB 接続（SQLite または PostgreSQL ラッパー）を新規生成する。
    クラウド PostgreSQL（Neon 等）のスリープ復帰時の一時切断に備えて1回リトライを行う。
    """
    if IS_POSTGRES:
        if psycopg is None:
            raise RuntimeError("PostgreSQL に接続するには psycopg パッケージが必要です。")
        try:
            conn = psycopg.connect(DATABASE_URL, row_factory=dict_row, connect_timeout=15)
        except psycopg.OperationalError:
            time.sleep(0.5)
            conn = psycopg.connect(DATABASE_URL, row_factory=dict_row, connect_timeout=15)
        return _PostgresConnectionWrapper(conn)

    db_dir = os.path.dirname(os.path.abspath(DB_PATH))
    if db_dir:
        os.makedirs(db_dir, exist_ok=True)
    conn = sqlite3.connect(DB_PATH, timeout=30.0)
    conn.row_factory = sqlite3.Row  # 辞書のようにカラム名でアクセスできる
    conn.execute("PRAGMA foreign_keys = ON")  # 外部キー制約を有効化
    return conn


def get_db():
    """データベース接続を返す。
    Flask コンテキスト内ではリクエストごとに 1 接続を共有し、外部 DB 接続コストを削減する。
    """
    if has_app_context():
        shared = getattr(g, "_shared_db_conn", None)
        if shared is None:
            shared = _RequestScopedConnection(_create_raw_connection())
            g._shared_db_conn = shared
        return shared

    return _create_raw_connection()


def close_db(e=None):
    """リクエスト終了時 (teardown_appcontext) に共有 DB 接続を確実に閉じる。"""
    shared = g.pop("_shared_db_conn", None)
    if shared is not None:
        shared.real_close()


def insert_returning_id(conn, sql, params=()):
    """INSERT 文を実行し、生成された id を返す（SQLite / PostgreSQL 両対応）。"""
    if IS_POSTGRES:
        pg_sql = f"{sql.rstrip().rstrip(';')} RETURNING id"
        cur = conn.execute(pg_sql, params)
        row = cur.fetchone()
        return row["id"]
    cur = conn.execute(sql, params)
    return cur.lastrowid


def init_db():
    """全テーブルを作成する。アプリ起動時に一度だけ呼ぶ。"""
    conn = get_db()
    if not IS_POSTGRES:
        conn.execute("PRAGMA journal_mode = WAL;")
    cursor = conn.cursor()

    pk_type = "SERIAL PRIMARY KEY" if IS_POSTGRES else "INTEGER PRIMARY KEY AUTOINCREMENT"
    dt_type = "TIMESTAMP" if IS_POSTGRES else "DATETIME"
    dt_default = (
        "(CURRENT_TIMESTAMP AT TIME ZONE 'Asia/Tokyo')"
        if IS_POSTGRES
        else "(datetime('now', 'localtime'))"
    )
    blob_type = "BYTEA" if IS_POSTGRES else "BLOB"

    # ユーザーテーブル
    cursor.execute(f"""
        CREATE TABLE IF NOT EXISTS users (
            id            {pk_type},
            username      TEXT      NOT NULL,
            email         TEXT      NOT NULL UNIQUE,
            password_hash TEXT      NOT NULL,
            is_admin      INTEGER   NOT NULL DEFAULT 0,
            created_at    {dt_type} DEFAULT {dt_default}
        )
    """)

    # 目標テーブル
    cursor.execute(f"""
        CREATE TABLE IF NOT EXISTS goals (
            id          {pk_type},
            user_id     INTEGER   NOT NULL,
            title       TEXT      NOT NULL,
            description TEXT,
            is_archived INTEGER   NOT NULL DEFAULT 0,
            created_at  {dt_type} DEFAULT {dt_default},
            FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
        )
    """)

    # ミッションテーブル
    cursor.execute(f"""
        CREATE TABLE IF NOT EXISTS missions (
            id           {pk_type},
            goal_id      INTEGER   NOT NULL,
            user_id      INTEGER   NOT NULL,
            content      TEXT      NOT NULL,
            date         DATE      NOT NULL,
            is_completed INTEGER   NOT NULL DEFAULT 0,
            completed_at {dt_type},
            UNIQUE (goal_id, date),
            FOREIGN KEY (goal_id) REFERENCES goals(id) ON DELETE CASCADE,
            FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
        )
    """)

    # 共有投稿テーブル（1ミッションにつき1投稿制約）
    cursor.execute(f"""
        CREATE TABLE IF NOT EXISTS posts (
            id          {pk_type},
            user_id     INTEGER   NOT NULL,
            mission_id  INTEGER   NOT NULL UNIQUE,
            comment     TEXT,
            image_path  TEXT,
            created_at  {dt_type} DEFAULT {dt_default},
            FOREIGN KEY (user_id)    REFERENCES users(id)    ON DELETE CASCADE,
            FOREIGN KEY (mission_id) REFERENCES missions(id) ON DELETE CASCADE
        )
    """)

    # リアクションテーブル
    cursor.execute(f"""
        CREATE TABLE IF NOT EXISTS reactions (
            id         {pk_type},
            post_id    INTEGER   NOT NULL,
            user_id    INTEGER   NOT NULL,
            created_at {dt_type} DEFAULT {dt_default},
            UNIQUE (post_id, user_id),
            FOREIGN KEY (post_id)  REFERENCES posts(id) ON DELETE CASCADE,
            FOREIGN KEY (user_id)  REFERENCES users(id) ON DELETE CASCADE
        )
    """)

    # フォローテーブル
    cursor.execute(f"""
        CREATE TABLE IF NOT EXISTS follows (
            id           {pk_type},
            follower_id  INTEGER   NOT NULL,
            following_id INTEGER   NOT NULL,
            created_at   {dt_type} DEFAULT {dt_default},
            UNIQUE (follower_id, following_id),
            CHECK (follower_id != following_id),
            FOREIGN KEY (follower_id)  REFERENCES users(id) ON DELETE CASCADE,
            FOREIGN KEY (following_id) REFERENCES users(id) ON DELETE CASCADE
        )
    """)

    # アップロード画像永続化テーブル（Render 無料プランのディスク消去対策）
    cursor.execute(f"""
        CREATE TABLE IF NOT EXISTS uploaded_images (
            filename     TEXT        PRIMARY KEY,
            content_type TEXT        NOT NULL,
            data         {blob_type} NOT NULL,
            post_id      INTEGER,
            created_at   {dt_type}   DEFAULT {dt_default},
            FOREIGN KEY (post_id) REFERENCES posts(id) ON DELETE CASCADE
        )
    """)

    # AI 利用回数管理テーブル（スピンダウン・Cookie破棄に耐えるDB永続レート制限）
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS ai_usage (
            user_id     INTEGER NOT NULL,
            date        DATE    NOT NULL,
            regen_count INTEGER NOT NULL DEFAULT 0,
            gen_count   INTEGER NOT NULL DEFAULT 0,
            PRIMARY KEY (user_id, date),
            FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
        )
    """)

    # 不適切投稿の通報テーブル
    cursor.execute(f"""
        CREATE TABLE IF NOT EXISTS post_reports (
            id          {pk_type},
            post_id     INTEGER   NOT NULL,
            reporter_id INTEGER   NOT NULL,
            reason      TEXT      NOT NULL,
            status      TEXT      NOT NULL DEFAULT 'open',
            created_at  {dt_type} DEFAULT {dt_default},
            UNIQUE (post_id, reporter_id),
            FOREIGN KEY (post_id)     REFERENCES posts(id) ON DELETE CASCADE,
            FOREIGN KEY (reporter_id) REFERENCES users(id) ON DELETE CASCADE
        )
    """)

    # 既存テーブルへの安全マイグレーション（users.is_admin, goals.is_archived, uploaded_images.post_id）
    if IS_POSTGRES:
        cursor.execute(
            "ALTER TABLE users ADD COLUMN IF NOT EXISTS is_admin INTEGER NOT NULL DEFAULT 0"
        )
        cursor.execute(
            "ALTER TABLE goals ADD COLUMN IF NOT EXISTS is_archived INTEGER NOT NULL DEFAULT 0"
        )
        cursor.execute(
            "ALTER TABLE uploaded_images ADD COLUMN IF NOT EXISTS post_id INTEGER REFERENCES posts(id) ON DELETE CASCADE"
        )
    else:
        user_cols = {row["name"] for row in cursor.execute("PRAGMA table_info(users)").fetchall()}
        if "is_admin" not in user_cols:
            cursor.execute("ALTER TABLE users ADD COLUMN is_admin INTEGER NOT NULL DEFAULT 0")

        goal_cols = {row["name"] for row in cursor.execute("PRAGMA table_info(goals)").fetchall()}
        if "is_archived" not in goal_cols:
            cursor.execute("ALTER TABLE goals ADD COLUMN is_archived INTEGER NOT NULL DEFAULT 0")

        img_cols = {row["name"] for row in cursor.execute("PRAGMA table_info(uploaded_images)").fetchall()}
        if "post_id" not in img_cols:
            cursor.execute("ALTER TABLE uploaded_images ADD COLUMN post_id INTEGER REFERENCES posts(id) ON DELETE CASCADE")

    # 環境変数 ADMIN_EMAILS（カンマ区切り）に含まれる既存ユーザーへ管理者権限を自動反映
    raw_admins = os.getenv("ADMIN_EMAILS") or ""
    admin_emails = [e.strip().lower() for e in raw_admins.split(",") if e.strip()]
    for admin_email in admin_emails:
        cursor.execute("UPDATE users SET is_admin = 1 WHERE LOWER(email) = ?", (admin_email,))

    # 旧重複インデックスの整理とパフォーマンス・FK削除用インデックス作成
    cursor.execute("DROP INDEX IF EXISTS idx_reactions_post")
    cursor.execute("DROP INDEX IF EXISTS idx_follows_follower")

    cursor.execute("CREATE INDEX IF NOT EXISTS idx_missions_user_date ON missions(user_id, date)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_missions_completed ON missions(user_id, is_completed, completed_at)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_goals_user ON goals(user_id, is_archived)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_posts_user ON posts(user_id)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_posts_created_at ON posts(created_at DESC)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_reactions_user ON reactions(user_id)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_follows_following ON follows(following_id)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_uploaded_images_post ON uploaded_images(post_id)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_post_reports_status ON post_reports(status, created_at DESC)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_post_reports_post ON post_reports(post_id)")
    # ここまで作成した全テーブル・追加カラム・基本インデックスを先に確定コミットする
    conn.commit()

    # posts(mission_id) のユニークインデックス作成（既存DBに重複データがある場合は通常インデックスへフォールバック）
    try:
        cursor.execute("DROP INDEX IF EXISTS idx_posts_mission")
        cursor.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_posts_mission_unique ON posts(mission_id)")
        conn.commit()
    except INTEGRITY_ERRORS:
        conn.rollback()
        cursor = conn.cursor()
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_posts_mission ON posts(mission_id)")
        conn.commit()
    conn.close()
    db_kind = "PostgreSQL" if IS_POSTGRES else "SQLite"
    print(f"データベースの初期化が完了しました ({db_kind})。")

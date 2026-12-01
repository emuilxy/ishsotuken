import sqlite3
import os

# データベースファイルのパス（環境変数 DB_PATH があれば優先。Render の永続ディスク等に対応）
DB_PATH = os.getenv("DB_PATH", os.path.join(os.path.dirname(__file__), "missions.db"))


def get_db():
    """データベース接続を返す。Row型で取得できるよう設定する。"""
    db_dir = os.path.dirname(os.path.abspath(DB_PATH))
    if db_dir:
        os.makedirs(db_dir, exist_ok=True)
    conn = sqlite3.connect(DB_PATH, timeout=30.0)
    conn.row_factory = sqlite3.Row  # 辞書のようにカラム名でアクセスできる
    conn.execute("PRAGMA foreign_keys = ON")  # 外部キー制約を有効化
    return conn


def init_db():
    """全テーブルを作成する。アプリ起動時に一度だけ呼ぶ。"""
    conn = get_db()
    conn.execute("PRAGMA journal_mode = WAL;")
    cursor = conn.cursor()

    # ユーザーテーブル
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS users (
            id           INTEGER PRIMARY KEY AUTOINCREMENT,
            username     TEXT    NOT NULL,
            email        TEXT    NOT NULL UNIQUE,
            password_hash TEXT   NOT NULL,
            created_at   DATETIME DEFAULT (datetime('now', 'localtime'))
        )
    """)

    # 目標テーブル
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS goals (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id     INTEGER NOT NULL,
            title       TEXT    NOT NULL,
            description TEXT,
            created_at  DATETIME DEFAULT (datetime('now', 'localtime')),
            FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
        )
    """)

    # ミッションテーブル
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS missions (
            id           INTEGER PRIMARY KEY AUTOINCREMENT,
            goal_id      INTEGER NOT NULL,
            user_id      INTEGER NOT NULL,
            content      TEXT    NOT NULL,
            date         DATE    NOT NULL,
            is_completed INTEGER NOT NULL DEFAULT 0,  -- 0: 未達成, 1: 達成済み
            completed_at DATETIME,
            FOREIGN KEY (goal_id) REFERENCES goals(id) ON DELETE CASCADE,
            FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
        )
    """)

    # 共有投稿テーブル
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS posts (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id     INTEGER NOT NULL,
            mission_id  INTEGER NOT NULL,
            comment     TEXT,
            image_path  TEXT,
            created_at  DATETIME DEFAULT (datetime('now', 'localtime')),
            FOREIGN KEY (user_id)    REFERENCES users(id)    ON DELETE CASCADE,
            FOREIGN KEY (mission_id) REFERENCES missions(id) ON DELETE CASCADE
        )
    """)

    # リアクションテーブル
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS reactions (
            id         INTEGER PRIMARY KEY AUTOINCREMENT,
            post_id    INTEGER NOT NULL,
            user_id    INTEGER NOT NULL,
            created_at DATETIME DEFAULT (datetime('now', 'localtime')),
            UNIQUE (post_id, user_id),  -- 1ユーザー1投稿につき1リアクションのみ
            FOREIGN KEY (post_id)  REFERENCES posts(id) ON DELETE CASCADE,
            FOREIGN KEY (user_id)  REFERENCES users(id) ON DELETE CASCADE
        )
    """)

    # フォローテーブル
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS follows (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            follower_id INTEGER NOT NULL,  -- フォローする側
            following_id INTEGER NOT NULL, -- フォローされる側
            created_at  DATETIME DEFAULT (datetime('now', 'localtime')),
            UNIQUE (follower_id, following_id),  -- 同じ組み合わせは1件のみ
            FOREIGN KEY (follower_id)  REFERENCES users(id) ON DELETE CASCADE,
            FOREIGN KEY (following_id) REFERENCES users(id) ON DELETE CASCADE
        )
    """)

    # パフォーマンス改善用インデックス
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_missions_user_date ON missions(user_id, date)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_missions_completed ON missions(user_id, is_completed)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_goals_user ON goals(user_id)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_posts_user ON posts(user_id)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_reactions_post ON reactions(post_id)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_follows_follower ON follows(follower_id)")

    conn.commit()
    conn.close()
    print("データベースの初期化が完了しました。")

"""
データベース処理
注文者の情報・注文履歴を保存・取得します
SQLiteという無料のデータベースを使います
"""
import sqlite3
from datetime import datetime, date
from typing import List, Optional, Dict

DB_PATH = "order.db"


def init_db():
    """データベースのテーブルを初期化する（初回起動時に1回だけ実行）"""
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()

    # ユーザーテーブル（注文者の情報を保存）
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS users (
            user_id TEXT PRIMARY KEY,
            display_name TEXT,
            last_interaction TIMESTAMP,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)

    # 注文テーブル（誰が・何を・いくつ注文したかを保存）
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS orders (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id TEXT NOT NULL,
            item_name TEXT NOT NULL,
            variant TEXT DEFAULT '',
            quantity INTEGER NOT NULL,
            order_date TEXT NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (user_id) REFERENCES users(user_id)
        )
    """)

    conn.commit()
    conn.close()
    print("✅ データベースの初期化が完了しました")


def upsert_user(user_id: str, display_name: Optional[str] = None):
    """注文者の情報を登録・更新する"""
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    now = datetime.now().isoformat()

    cursor.execute("""
        INSERT INTO users (user_id, display_name, last_interaction)
        VALUES (?, ?, ?)
        ON CONFLICT(user_id) DO UPDATE SET
            last_interaction = ?,
            display_name = COALESCE(?, display_name)
    """, (user_id, display_name, now, now, display_name))

    conn.commit()
    conn.close()


def save_order(user_id: str, item_name: str, variant: str, quantity: int) -> int:
    """
    注文を保存する
    保存した注文のIDを返す（キャンセル時に使う）
    """
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    today = date.today().strftime("%Y-%m-%d")

    cursor.execute(
        "INSERT INTO orders (user_id, item_name, variant, quantity, order_date) VALUES (?, ?, ?, ?, ?)",
        (user_id, item_name, variant, quantity, today)
    )
    order_id = cursor.lastrowid
    conn.commit()
    conn.close()
    return order_id


def cancel_last_order(user_id: str, item_name: str, variant: str) -> bool:
    """
    指定した商品の直近の注文をキャンセルする（今日分のみ）
    キャンセルできたら True、対象がなければ False を返す
    """
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    today = date.today().strftime("%Y-%m-%d")

    # 今日の同じ商品で最後の注文を取得
    cursor.execute("""
        SELECT id FROM orders
        WHERE user_id = ? AND item_name = ? AND variant = ? AND order_date = ?
        ORDER BY created_at DESC
        LIMIT 1
    """, (user_id, item_name, variant, today))

    row = cursor.fetchone()
    if not row:
        conn.close()
        return False

    cursor.execute("DELETE FROM orders WHERE id = ?", (row[0],))
    conn.commit()
    conn.close()
    return True


def get_orders_by_date(target_date: str) -> List[Dict]:
    """
    指定した日の全注文を取得する
    target_date は "YYYY-MM-DD" 形式
    """
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()

    cursor.execute("""
        SELECT item_name, variant, quantity, user_id
        FROM orders
        WHERE order_date = ?
        ORDER BY item_name, variant
    """, (target_date,))

    rows = cursor.fetchall()
    conn.close()

    return [
        {"item_name": row[0], "variant": row[1], "quantity": row[2], "user_id": row[3]}
        for row in rows
    ]


def get_user_count() -> int:
    """登録ユーザー数を取得"""
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    cursor.execute("SELECT COUNT(*) FROM users")
    count = cursor.fetchone()[0]
    conn.close()
    return count


def get_today_order_count() -> int:
    """今日の注文件数を取得"""
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    today = date.today().strftime("%Y-%m-%d")
    cursor.execute("SELECT COUNT(*) FROM orders WHERE order_date = ?", (today,))
    count = cursor.fetchone()[0]
    conn.close()
    return count

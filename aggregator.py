"""
集計処理
注文をまとめてケース単位に換算します

例：玉ねぎMサイズを30人から合計150個注文された場合
    → 1ケース=30個なので、5ケース と換算します
"""
from datetime import date, timedelta
from typing import Dict, List

from database import get_orders_by_date
from order_config import PRODUCTS


def _parse_date(date_str: str) -> str:
    """
    日付文字列を "YYYY-MM-DD" 形式に整える
    すでにその形式の場合はそのまま返す
    """
    # すでに正しい形式なら何もしない
    try:
        date.fromisoformat(date_str)
        return date_str
    except ValueError:
        return date.today().strftime("%Y-%m-%d")


def _build_product_key(item_name: str, variant: str) -> str:
    """商品名とサイズからキーを作る（例: "玉ねぎ___Mサイズ"）"""
    return f"{item_name}___{variant}"


def get_summary(target_date: str) -> str:
    """
    指定した日の注文を集計してケース換算し、文章にして返す

    引数：
        target_date: "YYYY-MM-DD" 形式の日付

    返り値：
        集計結果の文章（LINEに送れる形式）
    """
    orders = get_orders_by_date(target_date)

    if not orders:
        return f"📦 {target_date} の注文はまだありません。"

    # 商品ごとに個数を合計する
    totals: Dict[str, int] = {}
    for order in orders:
        key = _build_product_key(order["item_name"], order["variant"])
        totals[key] = totals.get(key, 0) + order["quantity"]

    # 集計テキストを組み立てる
    lines = [f"📊 {target_date} の集計結果\n"]

    # 注文が設定ファイルに登録されているもの
    found_keys = []
    for key, total_qty in sorted(totals.items()):
        config = PRODUCTS.get(key)
        if config:
            found_keys.append(key)
            case_size = config["case_size"]
            full_cases = total_qty // case_size     # 完全なケース数
            remainder = total_qty % case_size        # 端数の個数

            if remainder == 0:
                case_text = f"{full_cases}ケース"
            else:
                case_text = f"{full_cases}ケース + {remainder}個"

            lines.append(
                f"🥦 {config['display']}\n"
                f"   合計 {total_qty}個 → {case_text}\n"
                f"   （1ケース={case_size}個）"
            )
        else:
            # 設定ファイルにない商品は別途表示
            item_name = key.split("___")[0]
            variant = key.split("___")[1] if "___" in key else ""
            display = f"{item_name} {variant}".strip()
            lines.append(
                f"❓ {display}\n"
                f"   合計 {total_qty}個（ケース設定なし）"
            )

    # 注文者数も追加
    unique_users = len(set(o["user_id"] for o in orders))
    lines.append(f"\n👥 注文者数: {unique_users}人")
    lines.append(f"📝 注文件数: {len(orders)}件")

    return "\n".join(lines)


def get_today_summary() -> str:
    """今日の集計を取得する"""
    today = date.today().strftime("%Y-%m-%d")
    return get_summary(today)


def get_yesterday_summary() -> str:
    """昨日の集計を取得する"""
    yesterday = (date.today() - timedelta(days=1)).strftime("%Y-%m-%d")
    return get_summary(yesterday)

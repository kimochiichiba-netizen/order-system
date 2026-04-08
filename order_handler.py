"""
注文メッセージの解析処理
Claude AIを使って「玉ねぎMサイズ5個」のようなメッセージを
機械が読めるデータ（JSON）に変換します
"""
import os
import json
from typing import Dict

import anthropic

from order_config import SYSTEM_PROMPT

# Claude AIクライアントの初期化
client = anthropic.Anthropic(api_key=os.environ.get("ANTHROPIC_API_KEY"))


def parse_order_message(user_message: str) -> Dict:
    """
    ユーザーのメッセージを解析して注文情報を取り出す

    例：
      「玉ねぎMサイズ5個」 → {"type": "order", "item": "玉ねぎ", "variant": "Mサイズ", "quantity": 5}
      「集計」             → {"type": "aggregate"}
      「よろしく」         → {"type": "unknown"}

    引数：
        user_message: LINEで送られてきたテキスト

    返り値：
        解析結果の辞書（dictという入れ物）
    """
    try:
        response = client.messages.create(
            model="claude-haiku-4-5-20251001",  # 速くて安いモデルを使用
            max_tokens=200,
            system=SYSTEM_PROMPT,
            messages=[{"role": "user", "content": user_message}],
        )

        raw_text = response.content[0].text.strip()
        print(f"🤖 AI解析結果: {raw_text}")

        result = json.loads(raw_text)
        return result

    except json.JSONDecodeError as e:
        print(f"⚠️  JSON解析エラー: {e} / 元のテキスト: {raw_text}")
        return {"type": "unknown"}
    except anthropic.APIConnectionError:
        print("❌ Claude API接続エラー")
        return {"type": "error", "reason": "connection"}
    except anthropic.RateLimitError:
        print("❌ Claude APIレート制限")
        return {"type": "error", "reason": "rate_limit"}
    except Exception as e:
        print(f"❌ 予期しないエラー: {e}")
        return {"type": "unknown"}

"""
メインプログラム
LINE Botのサーバーとして動きます
注文者からのメッセージを受け取り、自動で集計します
"""
import os
from dotenv import load_dotenv

# 環境変数を .env ファイルから読み込む（最初に実行する必要があります）
load_dotenv()

from fastapi import FastAPI, Request, HTTPException, Header
from fastapi.responses import JSONResponse
from linebot.v3 import WebhookHandler
from linebot.v3.exceptions import InvalidSignatureError
from linebot.v3.messaging import (
    Configuration,
    ApiClient,
    MessagingApi,
    ReplyMessageRequest,
    TextMessage,
)
from linebot.v3.webhooks import MessageEvent, TextMessageContent

from database import (
    init_db,
    upsert_user,
    save_order,
    cancel_last_order,
    get_user_count,
    get_today_order_count,
)
from order_handler import parse_order_message
from aggregator import get_today_summary, get_yesterday_summary, get_summary
from order_config import SYSTEM_NAME, ADMIN_LINE_USER_IDS, PRODUCTS

# 環境変数の読み込み
LINE_CHANNEL_SECRET = os.environ.get("LINE_CHANNEL_SECRET", "")
LINE_CHANNEL_ACCESS_TOKEN = os.environ.get("LINE_CHANNEL_ACCESS_TOKEN", "")

# 設定チェック
if not LINE_CHANNEL_SECRET:
    print("⚠️  警告: LINE_CHANNEL_SECRET が設定されていません")
if not LINE_CHANNEL_ACCESS_TOKEN:
    print("⚠️  警告: LINE_CHANNEL_ACCESS_TOKEN が設定されていません")
if not os.environ.get("ANTHROPIC_API_KEY"):
    print("⚠️  警告: ANTHROPIC_API_KEY が設定されていません")
if not ADMIN_LINE_USER_IDS:
    print("⚠️  警告: ADMIN_LINE_USER_IDS が設定されていません（集計コマンドが使えません）")

# FastAPIアプリの初期化
app = FastAPI(
    title=SYSTEM_NAME,
    description="野菜発注集計システム",
    version="1.0.0",
)

# データベースの初期化（起動時に1回実行）
init_db()

# LINE設定
handler = WebhookHandler(LINE_CHANNEL_SECRET)
line_config = Configuration(access_token=LINE_CHANNEL_ACCESS_TOKEN)


# ==================== エンドポイント定義 ====================

@app.get("/")
async def root():
    """動作確認用のエンドポイント"""
    return {
        "status": "running",
        "system": SYSTEM_NAME,
        "registered_users": get_user_count(),
        "today_orders": get_today_order_count(),
        "message": f"{SYSTEM_NAME}が正常に動作しています！",
    }


@app.get("/health")
async def health_check():
    """Railway等のサービスがサーバーの生存確認に使うエンドポイント"""
    return {"status": "healthy"}


@app.post("/webhook")
async def webhook(
    request: Request,
    x_line_signature: str = Header(None),
):
    """
    LINEからのメッセージを受け取るエンドポイント
    LINEがここにメッセージを送ってきます
    """
    body = await request.body()
    body_text = body.decode("utf-8")

    try:
        handler.handle(body_text, x_line_signature)
    except InvalidSignatureError:
        raise HTTPException(status_code=400, detail="Invalid signature")
    except Exception as e:
        print(f"Webhookエラー: {e}")
        return JSONResponse(content={"status": "error", "detail": str(e)})

    return JSONResponse(content={"status": "ok"})


# ==================== LINE メッセージ処理 ====================

@handler.add(MessageEvent, message=TextMessageContent)
def handle_text_message(event: MessageEvent):
    """
    注文者からテキストメッセージが届いたときの処理

    1. メッセージを受け取る
    2. AIで注文内容を解析する
    3. データベースに保存する
    4. LINEで返信する
    """
    user_id = event.source.user_id
    user_message = event.message.text.strip()

    print(f"📩 メッセージ受信 from {user_id[:8]}...: {user_message[:50]}")

    # ユーザー情報を更新（または新規登録）
    upsert_user(user_id)

    # Claude AIでメッセージを解析
    parsed = parse_order_message(user_message)
    msg_type = parsed.get("type", "unknown")

    # ==================== 注文の処理 ====================
    if msg_type == "order":
        item_name = parsed.get("item", "")
        variant = parsed.get("variant", "")
        quantity = parsed.get("quantity", 0)

        if not item_name or quantity <= 0:
            reply = "注文内容が読み取れませんでした。\n例: 「玉ねぎMサイズ 5個」のように送ってください。"
        else:
            save_order(user_id, item_name, variant, quantity)
            display = f"{item_name} {variant}".strip()
            reply = f"✅ 承りました！\n{display} {quantity}個\nご注文ありがとうございます。"
            print(f"📦 注文保存: {display} {quantity}個 by {user_id[:8]}...")

    # ==================== 今日の集計 ====================
    elif msg_type == "aggregate":
        if user_id not in ADMIN_LINE_USER_IDS and ADMIN_LINE_USER_IDS:
            reply = "集計は管理者のみ使用できます。"
        else:
            reply = get_today_summary()

    # ==================== 日付指定の集計 ====================
    elif msg_type == "aggregate_date":
        if user_id not in ADMIN_LINE_USER_IDS and ADMIN_LINE_USER_IDS:
            reply = "集計は管理者のみ使用できます。"
        else:
            target_date = parsed.get("date", "")
            if target_date:
                # 「昨日」チェック
                if "昨日" in user_message:
                    reply = get_yesterday_summary()
                else:
                    reply = get_summary(target_date)
            else:
                reply = get_today_summary()

    # ==================== 注文のキャンセル ====================
    elif msg_type == "cancel":
        item_name = parsed.get("item", "")
        variant = parsed.get("variant", "")
        display = f"{item_name} {variant}".strip()

        if cancel_last_order(user_id, item_name, variant):
            reply = f"🗑️ キャンセルしました。\n{display} の直近の注文を取り消しました。"
        else:
            reply = f"今日の {display} の注文が見つかりませんでした。"

    # ==================== エラー ====================
    elif msg_type == "error":
        reason = parsed.get("reason", "")
        if reason == "rate_limit":
            reply = "只今メッセージが集中しております。少し待ってから再度お送りください。"
        else:
            reply = "通信エラーが発生しました。しばらく待ってから再度お試しください。"

    # ==================== 使い方案内 ====================
    else:
        # 「ヘルプ」「使い方」が含まれていたら使い方を表示
        if any(word in user_message for word in ["ヘルプ", "使い方", "help", "？", "?"]):
            reply = _get_help_text()
        else:
            reply = (
                "注文を認識できませんでした🙏\n\n"
                "注文は以下のように送ってください：\n"
                "例: 「玉ねぎMサイズ 5個」\n"
                "例: 「じゃがいもM 10個」\n\n"
                "「ヘルプ」と送ると使い方が見られます。"
            )

    # LINEに返信
    with ApiClient(line_config) as api_client:
        messaging_api = MessagingApi(api_client)
        messaging_api.reply_message(
            ReplyMessageRequest(
                reply_token=event.reply_token,
                messages=[TextMessage(type="text", text=reply)],
            )
        )

    print(f"✅ 返信送信完了 to {user_id[:8]}...")


def _get_help_text() -> str:
    """使い方の説明テキストを返す"""
    # 商品リストを作成（最初の8件まで表示）
    product_samples = list(PRODUCTS.values())[:8]
    product_lines = "\n".join([f"・{p['display']}" for p in product_samples])

    return (
        f"📋 {SYSTEM_NAME} 使い方\n\n"
        f"【注文方法】\n"
        f"商品名とサイズ、個数を送ってください\n"
        f"例: 「玉ねぎMサイズ 5個」\n"
        f"例: 「大根 3本」\n\n"
        f"【取消方法】\n"
        f"「玉ねぎMサイズ 取消」のように送ってください\n\n"
        f"【取り扱い商品（一部）】\n"
        f"{product_lines}\n"
        f"他にも多数取り扱いがございます！\n\n"
        f"ご不明な点はスタッフまでお問い合わせください😊"
    )


# ==================== 管理用エンドポイント ====================

@app.get("/admin/summary")
async def get_summary_today():
    """[管理者用] 今日の集計結果を取得"""
    return {"summary": get_today_summary()}


@app.get("/admin/summary/{target_date}")
async def get_summary_by_date(target_date: str):
    """
    [管理者用] 指定した日の集計結果を取得
    例: /admin/summary/2026-04-04
    """
    return {"summary": get_summary(target_date)}


@app.get("/admin/stats")
async def get_stats():
    """[管理者用] 統計情報を表示"""
    return {
        "system": SYSTEM_NAME,
        "registered_users": get_user_count(),
        "today_orders": get_today_order_count(),
    }

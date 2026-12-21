import os
import time
import httpx
from learner_bridge import record_decision

TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
ALLOWED_CHAT_ID = os.getenv("TELEGRAM_CHAT_ID", "").strip()

def _api(method: str, payload: dict) -> dict:
    url = f"https://api.telegram.org/bot{TOKEN}/{method}"
    with httpx.Client(timeout=35.0) as client:
        r = client.post(url, json=payload)
        r.raise_for_status()
        return r.json()

def run_polling() -> None:
    if not TOKEN:
        raise RuntimeError("Set TELEGRAM_BOT_TOKEN environment variable first.")
    offset = 0
    print("Telegram approval bot is running...")
    while True:
        try:
            data = _api("getUpdates", {"offset": offset, "timeout": 25})
            for upd in data.get("result", []):
                offset = upd["update_id"] + 1
                cq = upd.get("callback_query")
                if not cq:
                    continue
                chat_id = str(cq.get("message", {}).get("chat", {}).get("id", ""))
                if ALLOWED_CHAT_ID and chat_id != ALLOWED_CHAT_ID:
                    continue
                cb_data = cq.get("data", "")
                if not cb_data.startswith("dec:"):
                    continue
                parts = cb_data.split(":")
                if len(parts) < 5:
                    continue
                _, opp_id, cat, src, action = parts[:5]
                summary = record_decision(opp_id, action, cat, src)

                _api("answerCallbackQuery", {
                    "callback_query_id": cq["id"],
                    "text": f"Saved: {action.upper()}",
                    "show_alert": False,
                })
                msg = cq.get("message", {})
                if msg.get("chat") and msg.get("message_id"):
                    old_txt = msg.get("text", "")
                    _api("editMessageText", {
                        "chat_id": msg["chat"]["id"],
                        "message_id": msg["message_id"],
                        "text": f"{old_txt}\n\n📌 القرار المسجّل: *{action.upper()}* (`{summary}`)",
                        "parse_mode": "Markdown",
                    })
        except Exception as ex:
            print("poll error:", ex)
            time.sleep(3)

if __name__ == "__main__":
    run_polling()

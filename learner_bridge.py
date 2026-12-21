import json
import os
import sqlite3
import time
from typing import Optional
import httpx
import learner

DB_PATH = os.getenv("HUNTER_DB", "hunter.db")
LOG_PATH = os.getenv("DECISIONS_LOG", "decisions_log.jsonl")

def _ntfy(msg: str, title: str = "Hunter Decision") -> None:
    topic = os.getenv("NTFY_TOPIC", "").strip()
    server = os.getenv("NTFY_SERVER", "https://ntfy.sh").rstrip("/")
    if not topic:
        return
    try:
        with httpx.Client(timeout=10.0) as client:
            client.post(
                f"{server}/{topic}",
                content=msg.encode("utf-8"),
                headers={"Title": title},
            )
    except Exception:
        pass

def _update_weight(conn: sqlite3.Connection, key: str, delta: float) -> None:
    cur = conn.cursor()
    tables = {r[0] for r in cur.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    if "weights" not in tables:
        return
    row = cur.execute("SELECT w FROM weights WHERE key=?", (key,)).fetchone()
    current = float(row[0]) if row else 1.0
    updated = round(max(0.2, min(3.0, current + delta)), 3)
    cur.execute(
        "INSERT INTO weights(key, w) VALUES(?, ?) ON CONFLICT(key) DO UPDATE SET w=excluded.w",
        (key, updated),
    )

def record_decision(opp_id: str, action: str, category: str = "other", source: str = "unknown") -> str:
    action = action.lower().strip()
    delta = 0.15 if action == "approve" else -0.10
    now = int(time.time())

    entry = {
        "ts": now,
        "opp_id": opp_id,
        "action": action,
        "category": category,
        "source": source,
    }
    with open(LOG_PATH, "a", encoding="utf-8") as f:
        f.write(json.dumps(entry, ensure_ascii=False) + "\n")

    if os.path.exists(DB_PATH):
        try:
            con = sqlite3.connect(DB_PATH)
            cur = con.cursor()
            tables = {r[0] for r in cur.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            if "decisions" in tables:
                cur.execute(
                    "INSERT INTO decisions(opp_id, decision, note, ts) VALUES(?, ?, ?, ?)",
                    (opp_id, action, f"{category}|{source}", now),
                )
            if category:
                _update_weight(con, f"cat:{category.lower()}", delta)
            if source:
                _update_weight(con, f"src:{source.lower()}", delta)
            con.commit()
            con.close()
        except Exception:
            pass

    try:
        learner.learn()
    except TypeError:
        pass

    summary = f"[{action.upper()}] opp={opp_id} | cat={category} | src={source}"
    _ntfy(summary, title="Chess $1->10 Feedback")
    return summary

def send_card(chat_id: str, opp_id: str, title: str, category: str, source: str, profit_est: float, url: str = "") -> None:
    token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
    if not token:
        raise RuntimeError("TELEGRAM_BOT_TOKEN is missing")
    safe_cat = (category or "other")[:16].replace(":", "_")
    safe_src = (source or "src")[:20].replace(":", "_")
    cb_approve = f"dec:{opp_id}:{safe_cat}:{safe_src}:approve"
    cb_skip = f"dec:{opp_id}:{safe_cat}:{safe_src}:skip"

    text = (
        f"♟️ *فرصة #{opp_id}*\n"
        f"• العنوان: {title[:140]}\n"
        f"• الفئة: `{category}` | المصدر: `{source}`\n"
        f"• الربح المتوقع: *+${profit_est:.2f}*"
    )
    if url:
        text += f"\n• الرابط: {url}"

    payload = {
        "chat_id": chat_id,
        "text": text,
        "parse_mode": "Markdown",
        "reply_markup": {
            "inline_keyboard": [[
                {"text": "✅ Approve", "callback_data": cb_approve[:64]},
                {"text": "⏭️ Skip", "callback_data": cb_skip[:64]},
            ]]
        },
    }
    with httpx.Client(timeout=15.0) as client:
        r = client.post(f"https://api.telegram.org/bot{token}/sendMessage", json=payload)
        r.raise_for_status()

import json
import logging
import os
import sys
import time
from typing import List, Dict, Any
import httpx

import db
import collector
import extractor
import profit
import notifier
import learner
from db_compat import detect_opp_table, safe_add_opp, safe_conn, safe_exists, safe_get_by_token, safe_learn
from learner_bridge import send_card

from config import POLL_MINUTES, CAPITAL_USD
from allocator import CandidateMove, allocate_portfolio
from llm_chess import chess_review
from deep_fetch import fetch_page_excerpt

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s"
)
log = logging.getLogger("main")
logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("httpcore").setLevel(logging.WARNING)

def _send_ntfy_summary(text: str) -> None:
    topic = os.getenv("NTFY_TOPIC", "").strip()
    server = os.getenv("NTFY_SERVER", "https://ntfy.sh").rstrip("/")
    if not topic:
        return
    with httpx.Client(timeout=12.0) as client:
        client.post(f"{server}/{topic}", content=text.encode("utf-8"), headers={"Title": "Chess $1->10 Portfolio"})

def _save_hold_trap(items: List[Dict[str, Any]]) -> None:
    if not items:
        return
    path = "hold_trap_log.json"
    existing = []
    if os.path.exists(path):
        try:
            existing = json.load(open(path, encoding="utf-8"))
        except Exception:
            existing = []
    existing.extend(items[-50:])
    with open(path, "w", encoding="utf-8") as f:
        json.dump(existing[-200:], f, ensure_ascii=False, indent=2)

def rec_token(i):
    tbl = detect_opp_table()
    try:
        with safe_conn(db) as c:
            row = c.execute(
                f"SELECT token FROM {tbl} WHERE id=?",
                (i,)
            ).fetchone()
            if row:
                return row[0] if not isinstance(row, dict) else row.get("token", str(i))
    except Exception:
        pass
    return str(i)

def cycle():
    w = db.get_weights()
    new = sent = 0
    candidate_moves: List[CandidateMove] = []
    records_by_id: Dict[str, Dict[str, Any]] = {}

    for it in collector.fetch():
        if safe_exists(db, it.get("uid", "")):
            continue

        if not it.get("body") and it.get("url"):
            it["body"] = fetch_page_excerpt(it["url"])

        d = extractor.extract(it)
        if d is None:
            safe_add_opp(db, {**it, "category": "blocked", "budget": 0, "status": "skipped"})
            continue

        new += 1
        budget = float(d.get("budget", 0.0))
        ev = profit.evaluate(d["category"], budget, w)

        rec = {
            **it,
            "category": d["category"],
            "budget": budget,
            "summary": d.get("summary", ""),
            "supplier_cost": ev["supplier_cost"],
            "fees": ev["fees"],
            "profit": ev["profit"],
            "margin": ev["margin"],
            "score": ev["score"],
            "status": "candidate",
        }
        i = safe_add_opp(db, rec)
        mid = str(i)
        records_by_id[mid] = rec

        kind = d.get("kind", "wanted")
        has_proof = kind in ("wanted", "bounty") or bool(d.get("has_buyer_proof", False))
        cash_cost = 0.0 if kind in ("wanted", "bounty") else max(0.0, float(ev.get("supplier_cost", 0.0)))
        est_payout = max(budget, float(ev.get("profit", 0.0)) + cash_cost)
        hold_hours = 0.5 if has_proof else 24.0
        risk_score = 0.0 if d.get("clear", True) else 0.85

        candidate_moves.append(CandidateMove(
            id=mid,
            title=it.get("title", "")[:120],
            kind="zero_cash_task" if (has_proof and cash_cost == 0.0) else kind,
            category=d["category"],
            cash_cost=cash_cost,
            est_payout=est_payout,
            hold_hours=hold_hours,
            has_buyer_proof=has_proof,
            risk_score=risk_score,
            url=it.get("url", ""),
            region_ok=bool(d.get("region_ok", True)),
        ))

    portfolio = allocate_portfolio(candidate_moves, cash_budget=CAPITAL_USD)
    _save_hold_trap([x for x in portfolio["blocked_moves"] if x.get("bucket") == "hold_trap"])

    llm_payload = [
        {
            "id": m.id,
            "title": m.title,
            "kind": m.kind,
            "category": m.category,
            "cash_cost": m.cash_cost,
            "est_payout": m.est_payout,
            "hold_hours": m.hold_hours,
            "has_buyer_proof": m.has_buyer_proof,
            "risk_score": m.risk_score,
        }
        for m in candidate_moves
    ]
    chess = chess_review(llm_payload)
    _move_ids = [str(x["id"]) for x in portfolio["selected_moves"]]
    _raw_chosen = {str(x) for x in (chess.get("chosen_ids") or []) if x is not None}
    chosen_set = (_raw_chosen & set(_move_ids)) or set(_move_ids)

    summary_lines = []
    for item in portfolio["selected_moves"]:
        mid = str(item["id"])
        if mid not in chosen_set and chosen_set:
            continue
        rec = records_by_id.get(mid)
        if not rec:
            continue
        try:
            _opp = safe_get_by_token(db, rec_token(int(mid)), rec)
            if isinstance(_opp, dict):
                _opp.setdefault("id", int(mid))
            _ok = notifier.notify(_opp)
            if _ok:
                sent += 1
            else:
                log.warning("notifier.notify returned False for mid=%s", mid)
            summary_lines.append(f"- [{item['bucket']}] {item['title']} (+${item.get('net_profit', 0):.2f})")
            tg_token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
            tg_chat = os.getenv("TELEGRAM_CHAT_ID", "").strip()
            if tg_token and tg_chat:
                try:
                    send_card(
                        tg_chat,
                        mid,
                        rec.get("title", ""),
                        rec.get("category", "other"),
                        rec.get("community", "src"),
                        float(item.get("net_profit", 0.0)),
                        rec.get("url", ""),
                    )
                except Exception as ex:
                    log.warning("tg send_card failed: %s", ex)
        except Exception as ex:
            log.error("notify failed: %s", ex)

    if summary_lines:
        msg = (
            f"Provider: {chess.get('provider')} | Projected: ${portfolio['projected_balance']:.2f}\n"
            + "\n".join(summary_lines[:5])
        )
        try:
            _send_ntfy_summary(msg)
        except Exception as ex:
            log.error("ntfy summary failed: %s", ex)

    learn_status = safe_learn()
    log.info(
        "cycle done: learn=%s new=%s selected=%s traps=%s notified=%s projected=$%.2f report=%s",
        learn_status,
        new,
        len(portfolio["selected_moves"]),
        sum(1 for x in portfolio["blocked_moves"] if x.get("bucket") == "hold_trap"),
        sent,
        portfolio["projected_balance"],
        db.report(),
    )

if __name__ == "__main__":
    db.init()
    once = "--once" in sys.argv
    while True:
        try:
            cycle()
        except Exception:
            log.exception("cycle error")
        if once:
            break
        time.sleep(POLL_MINUTES * 60)

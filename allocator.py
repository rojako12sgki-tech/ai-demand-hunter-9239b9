from dataclasses import dataclass
from typing import List, Dict, Any
from rapidfuzz import fuzz

from config import (
    CAPITAL_USD,
    MAX_HOLD_HOURS,
    REQUIRE_DEMAND_PROOF,
    MAX_PARALLEL_MOVES,
    PLATFORM_FEE_PCT,
    PAYMENT_FEE_PCT,
)

FEE_RATE = (PLATFORM_FEE_PCT + PAYMENT_FEE_PCT) / 100.0

@dataclass
class CandidateMove:
    id: str
    title: str
    kind: str               # "wanted" | "offer" | "bundle_deal" | "zero_cash_task"
    category: str
    cash_cost: float        # ما يخرج من $1 نقدًا
    est_payout: float       # العائد المتوقع
    hold_hours: float       # الزمن المتوقع للتسييل
    has_buyer_proof: bool   # هل يوجد طلب/مشتري فعلي مطابق؟
    risk_score: float       # 0.0 (آمن) .. 1.0 (عالي الخطورة)
    url: str = ""
    region_ok: bool = True

def match_score(demand_text: str, supply_text: str) -> float:
    if not demand_text or not supply_text:
        return 0.0
    return fuzz.token_set_ratio(demand_text.lower(), supply_text.lower()) / 100.0

def evaluate_move(m: CandidateMove, cash_budget: float = CAPITAL_USD) -> Dict[str, Any]:
    if not m.region_ok:
        return {"ok": False, "bucket": "rejected_geo", "score": -999.0, "reason": "مخالفة قيود المنطقة"}

    # منع فخ "الشراء والانتظار"
    if m.cash_cost > 0 and REQUIRE_DEMAND_PROOF and not m.has_buyer_proof:
        return {
            "ok": False,
            "bucket": "hold_trap",
            "score": -100.0,
            "reason": "شراء بدون مشتري مثبت (استراتيجية محروقة)"
        }

    # قيد السيولة النقدية
    if m.cash_cost > cash_budget:
        return {
            "ok": False,
            "bucket": "deferred_capital",
            "score": -50.0,
            "reason": f"يتطلب ${m.cash_cost:.2f} والمتاح ${cash_budget:.2f}"
        }

    fees = round(m.est_payout * FEE_RATE, 4)
    net_profit = round(m.est_payout - m.cash_cost - fees, 4)
    if net_profit <= 0 and m.kind != "zero_cash_task":
        return {"ok": False, "bucket": "negative_ev", "score": net_profit, "reason": "صافي ربح غير مجدٍ"}

    liquidity = 1.0 if m.has_buyer_proof else 0.25
    time_factor = 1.0 + max(0.0, m.hold_hours) * 1.5
    risk_penalty = 1.0 + max(0.0, min(1.0, m.risk_score)) * 3.0

    # تفضيل المعاملات السريعة ذات العائد الأعلى بالنسبة للكلفة
    efficiency = (net_profit + (0.4 if m.cash_cost == 0 else 0.0)) * liquidity
    score = round(efficiency / (time_factor * risk_penalty), 4)

    bucket = "zero_cash_fast" if m.cash_cost == 0 else "instant_flip"
    return {
        "ok": True,
        "bucket": bucket,
        "score": score,
        "net_profit": net_profit,
        "fees": fees,
        "hold_hours": m.hold_hours,
        "reason": "مشتري/مسار مثبت ضمن زمن قصير"
    }

def allocate_portfolio(moves: List[CandidateMove], cash_budget: float = CAPITAL_USD) -> Dict[str, Any]:
    remaining_cash = cash_budget
    selected = []
    blocked = []

    scored = []
    for m in moves:
        ev = evaluate_move(m, remaining_cash)
        scored.append((m, ev))

    scored.sort(key=lambda x: x[1]["score"], reverse=True)

    for m, ev in scored:
        if not ev["ok"]:
            blocked.append({"id": m.id, "title": m.title, **ev})
            continue
        if len(selected) >= MAX_PARALLEL_MOVES:
            continue
        if m.cash_cost <= remaining_cash:
            remaining_cash = round(remaining_cash - m.cash_cost, 4)
            selected.append({"id": m.id, "title": m.title, "cash_cost": m.cash_cost, **ev})

    projected_total = round(cash_budget + sum(x["net_profit"] for x in selected if "net_profit" in x), 4)
    return {
        "start_cash": cash_budget,
        "remaining_cash": remaining_cash,
        "selected_moves": selected,
        "projected_balance": projected_total,
        "blocked_moves": blocked,
    }

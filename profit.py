from typing import Any, Dict, Optional

from config import (
    CAPITAL_USD,
    MIN_BUDGET_USD,
    MIN_SPREAD_USD,
    PAYMENT_FEE_PCT,
    PLATFORM_FEE_PCT,
)

FEE_RATE = (PLATFORM_FEE_PCT + PAYMENT_FEE_PCT) / 100.0

def evaluate(category: str, budget: float, weights: Optional[Dict[str, Any]] = None) -> Dict[str, float]:
    budget = max(0.0, float(budget or 0.0))
    w = weights or {}
    cat_key = f"cat:{(category or 'other').lower()}"
    weight = float(w.get(cat_key, w.get(category, 1.0)) or 1.0)

    # في وضع $1 نمنع افتراض تكلفة شراء تتجاوز السيولة المتاحة
    if budget <= 0.0:
        supplier_cost = 0.0
        fees = 0.0
        profit = 0.0
        margin = 0.0
    else:
        supplier_cost = min(budget * 0.35, CAPITAL_USD) if budget > MIN_BUDGET_USD else 0.0
        fees = round(budget * FEE_RATE, 4)
        profit = round(budget - supplier_cost - fees, 4)
        margin = round(profit / budget, 4) if budget > 0 else 0.0

    viability = 1.0 if (budget >= MIN_BUDGET_USD and profit >= MIN_SPREAD_USD) else 0.35
    score = round(max(0.0, profit) * weight * viability, 4)

    return {
        "supplier_cost": round(supplier_cost, 4),
        "fees": fees,
        "profit": profit,
        "margin": margin,
        "score": score,
    }

"""Deterministic financial calculations using Decimal (never guesses costs)."""
from decimal import Decimal, InvalidOperation

def _d(val):
    if val is None:
        return None
    try:
        return Decimal(str(val))
    except (InvalidOperation, ValueError):
        return None

def evaluate(potential_usd, vendor_cost_usd=None, fee_usd=None, success_prob=None, time_hours=None):
    rev = _d(potential_usd)
    vc = _d(vendor_cost_usd)
    fees = _d(fee_usd)
    prob = _d(success_prob)
    if rev is None:
        return {
            "gross_profit_usd": None,
            "net_profit_usd": None,
            "expected_profit_usd": None,
            "verified": False,
            "note": "missing_revenue",
        }
    if vc is None or fees is None:
        return {
            "gross_profit_usd": float(rev),
            "net_profit_usd": None,
            "expected_profit_usd": None,
            "verified": False,
            "note": "costs_unknown",
        }
    net = rev - vc - fees
    expected = (net * prob) if prob is not None else None
    return {
        "gross_profit_usd": float(rev),
        "net_profit_usd": float(net.quantize(Decimal("0.01"))),
        "expected_profit_usd": float(expected.quantize(Decimal("0.01"))) if expected is not None else None,
        "verified": True,
        "note": "ok",
    }

def score(expected_profit=0.0, confidence=0.0, ease=0.5, risk=0.5, time_cost=0.5, weights=None):
    w = weights or {"P": 0.35, "C": 0.25, "E": 0.15, "R": 0.15, "T": 0.10}
    p_norm = min(max(float(expected_profit or 0.0) / 100.0, 0.0), 1.0)
    raw = w["P"] * p_norm + w["C"] * confidence + w["E"] * ease - w["R"] * risk - w["T"] * time_cost
    return round(raw, 4)
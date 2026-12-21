"""Critical Verification Engine: 5 reviewers prevent false confidence."""
from .settings import USER_PROFILE

def review(item, analysis, econ):
    issues = []
    missing = []
    confidence = 0.25

    # 1. Evidence reviewer
    if not item.get("url", "").startswith("https://"):
        issues.append("missing_https_evidence")
    else:
        confidence += 0.15

    # 2. Financial reviewer
    if analysis["potential_usd"] is None:
        missing.append("explicit_budget_or_price")
    if econ["net_profit_usd"] is None:
        missing.append("verified_vendor_and_fee_costs")
    else:
        confidence += 0.25

    # 3. Legal & Eligibility reviewer
    if analysis["eligibility"] == "excluded":
        return {"verdict": "reject", "confidence": 0.0, "issues": ["geo_restricted"], "missing": []}
    if analysis["eligibility"] == "unknown":
        missing.append("country_and_payment_eligibility_for_" + USER_PROFILE["country"])
    elif analysis["eligibility"] == "plausible_verify_terms":
        confidence += 0.15

    # 4. Capital Guardian
    if USER_PROFILE["max_auto_spend_usd"] == 0.0:
        missing.append("human_approval_required_before_any_spend_or_contract")

    # 5. Strategy challenger
    if analysis["opp_type"] == "job_salary":
        issues.append("not_a_fixed_price_arbitrage_deal")

    verdict = "needs_review" if confidence >= 0.4 else "low_evidence"
    return {
        "verdict": verdict,
        "confidence": round(min(confidence, 0.85), 2),
        "issues": issues,
        "missing": missing,
    }
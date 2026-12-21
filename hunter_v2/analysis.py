"""Conservative eligibility, classification, and budget extraction."""
import re
from .settings import COUNTRY

RESTRICTIONS = [
    r"\bus only\b", r"\busa only\b", r"\bus residents only\b",
    r"\bmust (?:live|reside|be based) in (?:the )?(?:us|usa|united states)\b",
    r"\b(?:uk|canada|europe|eu|germany|france) only\b",
]
WORLDWIDE = ("worldwide", "anywhere in the world", "global applicants", "work from anywhere")
BUDGET = re.compile(r"\b(?:budget|fixed price|project fee|project budget)\s*(?:is|of|:|=)?\s*\$\s*([0-9][0-9,]*(?:\.[0-9]{1,2})?)\b", re.I)
SALARY = re.compile(r"\b(?:salary|compensation|ote)\b|\$\s*[0-9]{2,3}k\b", re.I)

SKILLS = ("data", "excel", "pdf", "sheets", "python", "automation", "design", "security", "wordpress", "support", "assistant", "analyst")

def examine(item, country=COUNTRY):
    text = (item.get("title", "") + " " + item.get("body", ""))[:5000]
    lower = text.lower()
    blocked = bool(country != "US" and any(re.search(p, lower) for p in RESTRICTIONS))
    m = BUDGET.search(text)
    budget = float(m.group(1).replace(",", "")) if m else None
    is_salary = bool(SALARY.search(text)) and budget is None
    tags = sorted({t for t in SKILLS if re.search(r"\b" + t + r"\b", lower)})

    if blocked:
        eligibility, reason = "excluded", "country_restriction"
    elif any(s in lower for s in WORLDWIDE):
        eligibility, reason = "plausible_verify_terms", "worldwide_hint_needs_verification"
    else:
        eligibility, reason = "unknown", "no_explicit_country_terms"

    opp_type = "fixed_project" if budget is not None else ("job_salary" if is_salary else "general_remote")
    return {
        "eligibility": eligibility,
        "opp_type": opp_type,
        "potential_usd": budget,
        "net_profit_usd": None,
        "verified": False,
        "tags": tags,
        "reason": reason if blocked else ("cost_unknown_and_terms_unverified" if budget is not None else "no_fixed_budget"),
    }
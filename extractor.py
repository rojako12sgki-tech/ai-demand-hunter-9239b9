import re
from typing import Any, Dict, Optional

try:
    import analyzer as _analyzer
except Exception:
    _analyzer = None

PRICE_RE = re.compile(r"(?:\$|USD\s*)(\d+(?:\.\d+)?)", re.IGNORECASE)
BLOCK_RE = re.compile(r"\b(scam|nsfw|adult|casino|crypto\s*airdrop|mlm)\b", re.IGNORECASE)

CAT_KEYWORDS = {
    "python": ("python", "django", "fastapi", "pandas", "script", "bot", "scraper"),
    "ai": ("llm", "ai", "gpt", "gemini", "groq", "agent", "rag", "prompt"),
    "data": ("csv", "excel", "sheets", "sql", "data", "etl", "cleaning", "pdf"),
    "web": ("next.js", "react", "website", "landing", "frontend", "backend", "api"),
    "design": ("figma", "logo", "ui", "ux", "design", "thumbnail", "template"),
}

def _detect_category(text: str) -> str:
    low = text.lower()
    for cat, kws in CAT_KEYWORDS.items():
        if any(k in low for k in kws):
            return cat
    return "other"

def _detect_kind(text: str) -> str:
    low = text.lower()
    if "bounty" in low or "reward" in low:
        return "bounty"
    if any(k in low for k in ("hiring", "looking for", "need ", "wanted", "seeking", "مطلوب")):
        return "wanted"
    if any(k in low for k in ("bundle", "pack", "templates", "for sale", "sell", "عرض")):
        return "offer"
    return "wanted"

def extract(item: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    title = str(item.get("title") or "")
    body = str(item.get("body") or "")
    combined = f"{title}\n{body}".strip()
    if not combined:
        return None
    if BLOCK_RE.search(combined):
        return None

    prices = [float(x) for x in PRICE_RE.findall(combined) if 0 < float(x) < 100000]
    budget = max(prices) if prices else 0.0
    category = _detect_category(combined)
    kind = _detect_kind(combined)

    if _analyzer is not None:
        for fn_name in ("analyze", "extract", "classify"):
            fn = getattr(_analyzer, fn_name, None)
            if callable(fn):
                try:
                    res = fn(item)
                    if isinstance(res, dict):
                        return {
                            "category": res.get("category") or category,
                            "budget": float(res.get("budget", budget) or 0.0),
                            "summary": str(res.get("summary") or title[:180]),
                            "kind": res.get("kind") or kind,
                            "has_buyer_proof": bool(res.get("has_buyer_proof", kind in ("wanted", "bounty"))),
                            "clear": bool(res.get("clear", True)),
                            "region_ok": bool(res.get("region_ok", True)),
                        }
                except Exception:
                    break

    return {
        "category": category,
        "budget": budget,
        "summary": title[:180],
        "kind": kind,
        "has_buyer_proof": kind in ("wanted", "bounty"),
        "clear": True,
        "region_ok": True,
    }

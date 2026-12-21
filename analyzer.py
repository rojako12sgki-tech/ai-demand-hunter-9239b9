import json, re, time
from functools import lru_cache
from config import (MAX_AGE_H, MIN_BUDGET_USD, MIN_SPREAD_USD, PLATFORM_FEE_PCT, PAYMENT_FEE_PCT, SKILLS)

STOP = set("""the and for you your with that this from have has are was were not but can will who what when where how any all
out our their them they his her him she its into over under about than then too very just also more some such only own same other
need needed looking want wanted please hiring hire task request offer offering service services someone anyone help thanks thank
get got make made new use using like would could should job jobs work working paid pay paying budget price cheap best good great
https http www com one two per has had been being does did doing done each both few many most much must now here there""".split())
SYN = {"themes": "template", "theme": "template", "templates": "template", "logos": "logo", "branding": "logo", "bots": "bot",
       "chatbot": "bot", "scripts": "script", "scraper": "scrape", "scraping": "scrape", "scrapers": "scrape",
       "websites": "website", "site": "website", "spreadsheet": "excel", "spreadsheets": "excel", "sheets": "excel", "sheet": "excel",
       "automation": "automate", "automations": "automate", "gpt": "ai", "chatgpt": "ai", "llm": "ai", "editing": "edit",
       "editor": "edit", "designs": "design", "designer": "design", "translation": "translate", "translator": "translate",
       "transcription": "transcribe", "converter": "convert", "conversion": "convert", "pdfs": "pdf", "videos": "video"}

WANT = ["[hiring]", "[task]", "[request]", "wtb", "want to buy", "looking for", "need", "needed", "anyone who can", "can someone",
        "who can", "willing to pay", "will pay", "paying", "budget", "seeking", "i need", "we need", "wanted"]
OFFER = ["[for hire]", "[forhire]", "wts", "for sale", "selling", "i will", "i offer", "[offer]", "[service]", "available for",
         "commissions open", "comms open", "comm open", "my services", "[portfolio]", "services offered", "offering"]
FREE = ["free", "giveaway", "100% off", "100% discount", "freebie", "[free]", "for free", "no cost", "gratis", "lifetime deal"]
BOUNTY = ["bounty", "reward", "prize pool", "paid task", "pays $"]
PREMIUM = ["lifetime", "license", "licence", "premium", "pro plan", "course", "ebook", "subscription", "credits", "key"]
BLOCKED = ["hack into", "hack account", "hack someone", "password crack", "crack password", "ddos", "botnet", "keylogger", "steal",
           "carding", "spy on", "phishing", "bypass paywall", "cheat exam", "do my homework", "homework", "my assignment", "essay",
           "fake review", "account recovery", "crack software", "keygen", "nulled", "pirated", "fake id", "doxx", "ransomware",
           "buy accounts", "sell accounts", "account for sale", "otp bypass", "bypass verification", "like farm", "fake followers",
           "nsfw", "porn", "onlyfans", "escort", "casino", "betting", "carder", "cvv", "stolen"]
RISK = ["gift card", "western union", "seed phrase", "private key", "double your", "guaranteed profit", "pay first", "send first",
        "crypto only", "investment", "pyramid", "mlm", "referral", "credit card required", "card required", "whatsapp only",
        "telegram only", "dm me", "wire transfer", "advance fee", "too good to be true"]
CATEGORIES = {
    "python": ["python", "script", "scrape", "scraper", "scraping", "bot", "api", "django", "flask", "selenium", "automate", "cli"],
    "ai": ["ai", "chatgpt", "gpt", "llm", "openai", "prompt", "n8n", "zapier", "agent", "claude", "gemini", "stable diffusion", "midjourney"],
    "security": ["security", "pentest", "vulnerability", "audit", "hardening", "firewall", "ssl", "bug bounty", "malware analysis"],
    "data": ["excel", "spreadsheet", "google sheets", "csv", "data entry", "vba", "power bi", "dashboard", "pandas", "database", "sql"],
    "web": ["website", "landing page", "wordpress", "html", "css", "react", "shopify", "webflow", "frontend", "woocommerce", "wix"],
    "design": ["logo", "design", "thumbnail", "photoshop", "illustrator", "canva", "banner", "figma", "ui", "ux", "poster"],
    "video": ["video edit", "editing", "premiere", "after effects", "subtitle", "montage", "reel"],
    "files": ["convert", "pdf", "ocr", "transcribe", "translate", "transcription", "ebook", "formatting"],
    "writing": ["article", "copywriting", "blog post", "ghostwrite", "proofread"],
}
PRICE_RE = re.compile(r"(?:\$|us\$|usd\s?)\s?(\d{1,6}(?:[.,]\d{1,2})?)|(\d{1,6}(?:[.,]\d{1,2})?)\s?(?:\$|(?:usd|dollars?|bucks)\b)", re.I)


@lru_cache(maxsize=64)
def _rx(key):
    pats = [re.escape(x) for x in key]
    return re.compile(r"(?<!\w)(?:" + "|".join(pats) + r")(?!\w)")


def _count(patterns, text):
    return len(_rx(tuple(patterns)).findall(text.lower()))


def blocked(text):
    return _count(BLOCKED, text) > 0


def risk_flags(text):
    t = text.lower()
    return [r for r in RISK if r in t]


def prices(text):
    out = []
    for m in PRICE_RE.finditer(text or ""):
        v = m.group(1) or m.group(2)
        v = re.sub(r",(?=\d{3})", "", v).replace(",", ".")
        try:
            out.append(float(v))
        except ValueError:
            pass
    return [p for p in out if 0 < p < 100000]


def tokens(text):
    out = []
    for w in re.findall(r"\w{3,}", (text or "").lower()):
        if w.isdigit():
            continue
        w = SYN.get(w, w)
        if len(w) > 4 and w.endswith("s") and w not in SYN:
            w = w[:-1]
        w = SYN.get(w, w)
        if w not in STOP:
            out.append(w)
    return sorted(set(out))


def category(text, src_cat=""):
    best, sc = "", 0
    for c, kws in CATEGORIES.items():
        n = _count(kws, text)
        if n > sc:
            best, sc = c, n
    if sc == 0:
        return src_cat if src_cat in CATEGORIES else "other"
    return best


def detect_kind(title, body, src_cat=""):
    tl = title.lower()
    w = 2 * _count(WANT, title) + _count(WANT, body[:600])
    o = 2 * _count(OFFER, title) + _count(OFFER, body[:600])
    f = 2 * _count(FREE, title) + _count(FREE, body[:300])
    b = 2 * _count(BOUNTY, title) + _count(BOUNTY, body[:300])
    if tl.startswith(("[for hire]", "[forhire]", "[offer]")):
        o += 5
    if tl.startswith(("[hiring]", "[task]", "[request]")):
        w += 5
    if o > w:
        return "offer"
    if w > 0:
        return "wanted"
    if b > 0:
        return "bounty"
    if f > 0:
        return "free"
    return "other"


def classify(it, src_cat=""):
    title, body = it["title"], it.get("body", "")
    ps = prices(title) or prices(body[:700])
    text = title + " " + body[:700]
    return {"kind": detect_kind(title, body, src_cat), "category": category(text, src_cat),
            "pmin": min(ps) if ps else None, "pmax": max(ps) if ps else None,
            "tokens": json.dumps(tokens(title + " " + body[:300])), "flags": json.dumps(risk_flags(text))}


def fees(amount):
    return round(amount * (PLATFORM_FEE_PCT + PAYMENT_FEE_PCT) / 100, 2)


def fresh(ts):
    age_h = max(0.0, (time.time() - ts) / 3600)
    return max(0.25, 1 - 0.75 * age_h / MAX_AGE_H)


def age_min(ts):
    return int(max(0, time.time() - ts) / 60)


def _brief(p):
    return {"id": p["id"], "title": p["title"][:200], "url": p["url"], "community": p["community"], "author": p["author"],
            "price": p["pmax"] if p["kind"] == "wanted" else p["pmin"], "age_min": age_min(p["ts"]), "kind": p["kind"]}


def _w(weights, p):
    return weights.get("cat:" + p["category"], 1.0) * weights.get("src:" + (p["community"] or "").lower(), 1.0)


def similarity(ta, tb):
    a, b = set(ta), set(tb)
    sh = a & b
    if len(sh) < 2 or not a or not b:
        return 0.0, sh
    return len(sh) / min(len(a), len(b)), sh


def _diy(w):
    B = w["pmax"]
    if not B or B < MIN_BUDGET_USD or w["category"] not in SKILLS:
        return None
    f = fees(B)
    profit = round(B - f, 2)
    return {"budget": B, "cost": 0.0, "fees": f, "profit": profit, "margin": round(profit / B * 100, 1), "conf": 0.3}


def eval_wanted(w, offers, weights):
    """يقارن طلبًا جديدًا مع عروض مخزّنة، ويضيف خيار التنفيذ الذاتي إن كان ضمن مهاراتك."""
    B = w["pmax"]
    best = None
    alts = []
    tw = json.loads(w["tokens"])
    if B and B >= MIN_BUDGET_USD:
        for o in offers:
            if o["pmin"] is None or o["author"] == w["author"]:
                continue
            ratio, sh = similarity(tw, json.loads(o["tokens"]))
            if ratio < 0.5:
                continue
            f = fees(B)
            spread = round(B - o["pmin"] - f, 2)
            if spread < MIN_SPREAD_USD:
                continue
            conf = min(0.85, 0.35 + 0.12 * len(sh))
            cand = {"o": o, "spread": spread, "conf": conf, "f": f, "shared": sorted(sh)}
            alts.append(cand)
            if best is None or spread * conf > best["spread"] * best["conf"]:
                best = cand
    diy = _diy(w)
    if not best and not diy:
        return None
    wt = _w(weights, w) * fresh(w["ts"])
    m_score = best["spread"] * best["conf"] * wt if best else 0.0
    d_score = diy["profit"] * diy["conf"] * wt if diy else 0.0
    mode = "match" if m_score >= d_score and best else "diy"
    score = round(max(m_score, d_score), 2)
    pay = {"mode": mode, "category": w["category"], "community": w["community"], "score": score,
           "wanted": _brief(w), "flags": json.loads(w["flags"]), "diy": diy}
    if best:
        o = best["o"]
        pay["offer"] = _brief(o)
        pay["more_offers"] = [_brief(x["o"]) for x in sorted(alts, key=lambda z: -z["spread"]) if x["o"]["id"] != o["id"]][:2]
        pay["match"] = {"budget": B, "cost": o["pmin"], "fees": best["f"], "profit": best["spread"],
                        "margin": round(best["spread"] / B * 100, 1), "conf": best["conf"], "shared": best["shared"]}
        pay["flags"] = sorted(set(pay["flags"]) | set(json.loads(o["flags"])))
    profit = (best["spread"] if mode == "match" else diy["profit"])
    okey = f"m:{w['id']}:{best['o']['id']}" if mode == "match" else f"d:{w['id']}"
    return {"okey": okey, "kind": mode, "post_id": w["id"], "other_id": best["o"]["id"] if mode == "match" else None,
            "score": score, "profit": profit, "payload": pay}


def eval_offer(o, wanteds, weights):
    """عرض جديد: ابحث عن طلبات حديثة يغطيها بسعر أقل."""
    out = []
    for w in wanteds:
        r = eval_wanted(w, [o], weights)
        if r and r["kind"] == "match":
            out.append(r)
    return out


def eval_free(p, weights):
    ps = prices((p["title"] or "") + " " + (p["body"] or "")[:300])
    t = (p["title"] or "").lower()
    value = max(ps) if ps else (4.0 if _count(PREMIUM, t) else 0.5)
    score = round(min(value, 40) * 0.2 * fresh(p["ts"]) * _w(weights, p), 2)
    pay = {"mode": "free", "category": p["category"], "community": p["community"], "score": score,
           "wanted": _brief(p), "flags": json.loads(p["flags"]), "diy": None, "value": value}
    return {"okey": f"f:{p['id']}", "kind": "free", "post_id": p["id"], "other_id": None, "score": score,
            "profit": value, "payload": pay}


def heuristic_review(pay):
    n = pay.get("match") or pay.get("diy") or {}
    conf = int(100 * n.get("conf", 0.3))
    flags = pay.get("flags", [])
    risk = "high" if len(flags) >= 2 else ("medium" if flags else "low")
    mode = pay["mode"]
    reason = {"match": "يوجد عرض أقل من ميزانية الطلب بفارق يغطي الرسوم، والمطابقة بالكلمات المفتاحية فقط.",
              "diy": "طلب مدفوع ضمن مهاراتك، ويمكن تنفيذه بنفسك بلا تكلفة مورد.",
              "free": "عرض مجاني أو مكافأة معلنة؛ القيمة المقدّرة من النص فقط."}[mode]
    return {"ai": False, "provider": "rules", "verdict": "act" if pay["score"] >= 4 and risk == "low" else "watch",
            "confidence": conf, "risk": risk, "reason": reason,
            "counter": "قد يكون الطلب أُخذ فعلًا أو قد لا يتطابق العرض تمامًا مع المطلوب.",
            "unknowns": ["تفاصيل المطلوب الكاملة", "جودة البائع", "قبول المشتري"], "steps": ["افتح الرابط وتحقق من التفاصيل", "لا تدفع قبل التأكد"]}

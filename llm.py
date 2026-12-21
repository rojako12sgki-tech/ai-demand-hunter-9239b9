import json, re, time, threading, urllib.request, urllib.error
from config import env, USER_AGENT

SPECS = [
    ("groq", "GROQ_API_KEY", "https://api.groq.com/openai/v1", "GROQ_MODEL", "openai/gpt-oss-120b", 2.2),
    ("gemini", "GEMINI_API_KEY", "https://generativelanguage.googleapis.com/v1beta/openai", "GEMINI_MODEL", "gemini-2.5-flash", 1.0),
    ("openrouter", "OPENROUTER_API_KEY", "https://openrouter.ai/api/v1", "OPENROUTER_MODEL", "openrouter/free", 3.2),
    ("custom", "LLM_API_KEY", env("LLM_BASE_URL", "https://api.openai.com/v1"), "LLM_MODEL", "gpt-4o-mini", 1.0),
]
_lock = threading.Lock()
_providers = None


class Provider:
    def __init__(self, name, key, base, model, gap):
        self.name, self.key, self.base, self.model, self.gap = name, key, base, model, gap
        self.cooldown_until = 0.0
        self.disabled = False
        self.reason = ""
        self.calls = 0
        self.errors = 0
        self.last = 0.0


def providers():
    global _providers
    if _providers is None:
        _providers = []
        for name, keyvar, base, modelvar, model, gap in SPECS:
            keys = [k.strip() for k in env(keyvar).split(",") if k.strip()]
            for i, k in enumerate(keys):
                _providers.append(Provider(name if len(keys) == 1 else f"{name}#{i+1}", k, base, env(modelvar, model), gap))
    return _providers


def available():
    now = time.time()
    return any((not p.disabled) and p.cooldown_until <= now for p in providers())


def _call(p, messages, max_tokens):
    body = json.dumps({"model": p.model, "messages": messages, "temperature": 0, "max_tokens": max_tokens}).encode()
    req = urllib.request.Request(p.base.rstrip("/") + "/chat/completions", data=body, headers={
        "Content-Type": "application/json", "Authorization": "Bearer " + p.key, "User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=45) as r:
        j = json.loads(r.read())
    return j["choices"][0]["message"]["content"] or ""


def ask(prompt, system="", max_tokens=700):
    """يجرّب المزوّدين بالترتيب؛ عند الفشل أو انتهاء الحصة ينتقل للتالي. يرجع None إذا فشلوا جميعًا."""
    with _lock:
        msgs = ([{"role": "system", "content": system}] if system else []) + [{"role": "user", "content": prompt}]
        for p in providers():
            now = time.time()
            if p.disabled or p.cooldown_until > now:
                continue
            wait = p.last + p.gap - now
            if 0 < wait <= 6:
                time.sleep(wait)
            try:
                out = _call(p, msgs, max_tokens)
                p.last = time.time()
                p.calls += 1
                if out.strip():
                    return out
                p.cooldown_until = time.time() + 60
            except urllib.error.HTTPError as e:
                p.errors += 1
                try:
                    txt = e.read().decode("utf-8", "ignore")[:300]
                except Exception:
                    txt = ""
                if e.code == 429:
                    p.cooldown_until = time.time() + (6 * 3600 if re.search(r"day|daily|quota|exhaust", txt, re.I) else 90)
                    p.reason = "rate-limited"
                elif e.code == 402:
                    p.cooldown_until = time.time() + 6 * 3600
                    p.reason = "no credits"
                elif e.code in (400, 401, 403, 404):
                    p.disabled = True
                    p.reason = f"HTTP {e.code} (check key/model)"
                else:
                    p.cooldown_until = time.time() + 120
                    p.reason = f"HTTP {e.code}"
            except Exception as ex:
                p.errors += 1
                p.cooldown_until = time.time() + 60
                p.reason = type(ex).__name__
        return None


def ask_json(prompt, system="", max_tokens=700):
    out = ask(prompt, system, max_tokens)
    if not out:
        return None
    m = re.search(r"\{.*\}", out, re.S)
    if not m:
        return None
    try:
        return json.loads(m.group(0))
    except ValueError:
        return None


def status():
    now = time.time()
    rows = []
    for p in providers():
        st = "معطّل: " + p.reason if p.disabled else ("انتظار %ds: %s" % (p.cooldown_until - now, p.reason) if p.cooldown_until > now else "جاهز")
        rows.append({"name": p.name, "model": p.model, "state": st, "calls": p.calls, "errors": p.errors})
    return rows

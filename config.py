import os, sys
for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
BASE = os.path.dirname(os.path.abspath(__file__))


def _load_env():
    p = os.path.join(BASE, ".env")
    if os.path.exists(p):
        for line in open(p, encoding="utf-8-sig"):
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


_load_env()


def env(k, d=""):
    return os.environ.get(k, d)


def num(k, d):
    try:
        return float(env(k, str(d)))
    except ValueError:
        return float(d)


HARD_CAP_USD = 1.0
DB_PATH = env("HUNTER_DB", os.path.join(BASE, "hunter.db"))
POLL_SECONDS = int(num("POLL_SECONDS", 60))
OTHER_FEED_SECONDS = int(num("OTHER_FEED_SECONDS", 300))
MAX_AGE_H = num("MAX_AGE_HOURS", 5)
OFFER_MAX_AGE_H = num("OFFER_MAX_AGE_HOURS", 48)
MIN_BUDGET_USD = num("MIN_BUDGET_USD", 3)
MIN_SPREAD_USD = num("MIN_SPREAD_USD", 1)
PLATFORM_FEE_PCT = num("PLATFORM_FEE_PCT", 10)
PAYMENT_FEE_PCT = num("PAYMENT_FEE_PCT", 3)
NOTIFY_MIN_SCORE = num("NOTIFY_MIN_SCORE", 1.0)
NTFY_TOPIC = env("NTFY_TOPIC")
NTFY_SERVER = env("NTFY_SERVER", "https://ntfy.sh")
NTFY_DAILY_CAP = int(num("NTFY_DAILY_CAP", 180))
FREE_MAX_PER_DAY = int(num("FREE_MAX_PER_DAY", 15))
LLM_MAX_PER_HOUR = int(num("LLM_MAX_PER_HOUR", 80))
WORKERS = int(num("WORKERS", 8))
MAX_ALERTS_PER_RUN = int(num("MAX_ALERTS_PER_RUN", 10))
USER_AGENT = env("USER_AGENT", "windows:ai-demand-hunter:1.0 (personal research reader)")
SKILLS = set(x.strip() for x in env("SKILLS", "python,ai,data,web,files").split(",") if x.strip())

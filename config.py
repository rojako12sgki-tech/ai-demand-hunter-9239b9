import os

CAPITAL_USD = float(os.getenv("CAPITAL_USD", "1.0"))
TARGET_CAPITAL_USD = float(os.getenv("TARGET_CAPITAL_USD", "10.0"))
MAX_HOLD_HOURS = float(os.getenv("MAX_HOLD_HOURS", "1.0"))
REQUIRE_DEMAND_PROOF = os.getenv("REQUIRE_DEMAND_PROOF", "1") == "1"
MAX_PARALLEL_MOVES = int(os.getenv("MAX_PARALLEL_MOVES", "5"))

MIN_BUDGET_USD = float(os.getenv("MIN_BUDGET_USD", "1.0"))
MIN_SPREAD_USD = float(os.getenv("MIN_SPREAD_USD", "0.25"))
PLATFORM_FEE_PCT = float(os.getenv("PLATFORM_FEE_PCT", "5.0"))
PAYMENT_FEE_PCT = float(os.getenv("PAYMENT_FEE_PCT", "3.0"))
MAX_AGE_H = float(os.getenv("MAX_AGE_H", "24.0"))
POLL_MINUTES = int(os.getenv("POLL_MINUTES", "15"))

SKILLS = {"python", "ai", "data", "web", "design", "files", "video", "writing"}
DB_PATH = os.getenv("HUNTER_DB", "hunter.db")
HARD_CAP_USD = float(os.getenv("HARD_CAP_USD", str(CAPITAL_USD)))
NTFY_TOPIC = os.getenv("NTFY_TOPIC", "").strip()
NTFY_SERVER = os.getenv("NTFY_SERVER", "https://ntfy.sh").rstrip("/")
NTFY_DAILY_CAP = int(os.getenv("NTFY_DAILY_CAP", "30"))
FREE_MAX_PER_DAY = int(os.getenv("FREE_MAX_PER_DAY", "10"))

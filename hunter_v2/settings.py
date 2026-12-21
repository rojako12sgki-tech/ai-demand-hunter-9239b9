from pathlib import Path
import os

ROOT = Path(__file__).resolve().parent
DATABASE = ROOT / "opportunities_v2.sqlite3"

USER_PROFILE = {
    "region": "North Africa",
    "country": os.getenv("HUNTER_COUNTRY", "DZ").upper(),
    "student": True,
    "available_capital_usd": 1.0,
    "max_auto_spend_usd": 0.0,
    "require_human_approval": True,
    "preferred_cost": 0.0,
    "risk_tolerance": "low",
}

COUNTRY = USER_PROFILE["country"]
USER_AGENT = "AI-Demand-Hunter/2.0 (personal local research; zero auto-spend)"

# Public, legal RSS/JSON sources (no scraping behind logins)
SOURCES = [
    {"name": "WWR", "kind": "rss", "url": "https://weworkremotely.com/remote-jobs.rss"},
    {"name": "Arbeitnow", "kind": "json_arbeitnow", "url": "https://www.arbeitnow.com/api/job-board-api"},
    {"name": "RemoteOK", "kind": "json_remoteok", "url": "https://remoteok.com/api"},
    {"name": "Remotive", "kind": "json_remotive", "url": "https://remotive.com/api/remote-jobs?limit=100"},
    {"name": "Himalayas", "kind": "json_himalayas", "url": "https://himalayas.app/jobs/api?limit=100"},
]
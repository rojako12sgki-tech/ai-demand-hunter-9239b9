"""SQLite v2 storage with strict closing() and safe schema migration for Windows."""
from contextlib import closing
import json
import sqlite3
from .settings import DATABASE

DDL = [
    """CREATE TABLE IF NOT EXISTS sources (
      name TEXT PRIMARY KEY, ok_runs INTEGER NOT NULL DEFAULT 0,
      fail_runs INTEGER NOT NULL DEFAULT 0, last_count INTEGER NOT NULL DEFAULT 0,
      last_error TEXT, score REAL NOT NULL DEFAULT 0.5,
      updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
    )""",
    """CREATE TABLE IF NOT EXISTS opportunities (
      uid TEXT PRIMARY KEY, source TEXT NOT NULL, title TEXT NOT NULL,
      body TEXT NOT NULL, url TEXT NOT NULL, eligibility TEXT NOT NULL,
      opp_type TEXT NOT NULL DEFAULT 'general_remote',
      potential_usd REAL, net_profit_usd REAL, confidence REAL NOT NULL DEFAULT 0.0,
      score REAL NOT NULL DEFAULT 0.0, verdict TEXT NOT NULL DEFAULT 'low_evidence',
      reason TEXT NOT NULL, missing_json TEXT NOT NULL DEFAULT '[]',
      tags_json TEXT NOT NULL DEFAULT '[]',
      decision TEXT NOT NULL DEFAULT 'undecided',
      created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
    )""",
    """CREATE TABLE IF NOT EXISTS audit_log (
      id INTEGER PRIMARY KEY AUTOINCREMENT, event TEXT NOT NULL,
      uid TEXT, details TEXT, created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
    )""",
]

MIGRATIONS = {
    "opp_type": "TEXT NOT NULL DEFAULT 'general_remote'",
    "net_profit_usd": "REAL",
    "confidence": "REAL NOT NULL DEFAULT 0.0",
    "score": "REAL NOT NULL DEFAULT 0.0",
    "verdict": "TEXT NOT NULL DEFAULT 'low_evidence'",
    "missing_json": "TEXT NOT NULL DEFAULT '[]'",
    "tags_json": "TEXT NOT NULL DEFAULT '[]'",
}

def connect(path=DATABASE):
    c = sqlite3.connect(path)
    c.row_factory = sqlite3.Row
    return c

def _migrate_opportunities(c):
    cols = {r["name"] for r in c.execute("PRAGMA table_info(opportunities)").fetchall()}
    for col, col_def in MIGRATIONS.items():
        if col not in cols:
            c.execute(f"ALTER TABLE opportunities ADD COLUMN {col} {col_def}")

def init(path=DATABASE):
    with closing(connect(path)) as c:
        with c:
            for stmt in DDL:
                c.execute(stmt)
            _migrate_opportunities(c)

def update_source(name, ok, count, error=None, path=DATABASE):
    with closing(connect(path)) as c:
        with c:
            row = c.execute("SELECT ok_runs, fail_runs FROM sources WHERE name=?", (name,)).fetchone()
            ok_runs = (row["ok_runs"] if row else 0) + (1 if ok else 0)
            fail_runs = (row["fail_runs"] if row else 0) + (0 if ok else 1)
            total = ok_runs + fail_runs
            sc = round(ok_runs / total, 3) if total else 0.5
            c.execute("""INSERT INTO sources (name, ok_runs, fail_runs, last_count, last_error, score, updated_at)
              VALUES (?,?,?,?,?,?,CURRENT_TIMESTAMP)
              ON CONFLICT(name) DO UPDATE SET
                ok_runs=excluded.ok_runs, fail_runs=excluded.fail_runs,
                last_count=excluded.last_count, last_error=excluded.last_error,
                score=excluded.score, updated_at=CURRENT_TIMESTAMP""",
              (name, ok_runs, fail_runs, count, error, sc))

def list_sources(path=DATABASE):
    with closing(connect(path)) as c:
        return [dict(r) for r in c.execute("SELECT * FROM sources ORDER BY score DESC, name")]

def record(item, review, path=DATABASE):
    with closing(connect(path)) as c:
        with c:
            cur = c.execute("""INSERT OR IGNORE INTO opportunities
              (uid,source,title,body,url,eligibility,opp_type,potential_usd,net_profit_usd,confidence,score,verdict,reason,missing_json,tags_json)
              VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
              (item["uid"], item["source"], item["title"], item["body"], item["url"],
               review["eligibility"], review.get("opp_type", "general_remote"),
               review.get("potential_usd"), review.get("net_profit_usd"),
               review.get("confidence", 0.0), review.get("score", 0.0),
               review.get("verdict", "low_evidence"), review["reason"],
               json.dumps(review.get("missing", [])), json.dumps(review.get("tags", []))))
            return cur.rowcount == 1

def rows(path=DATABASE, limit=50):
    with closing(connect(path)) as c:
        return [dict(r) for r in c.execute("SELECT * FROM opportunities ORDER BY score DESC, confidence DESC, created_at DESC LIMIT ?", (limit,))]

def decide(uid, new_decision, path=DATABASE):
    if new_decision not in ("approved_for_review", "rejected"):
        raise ValueError("invalid decision")
    with closing(connect(path)) as c:
        with c:
            cur = c.execute("UPDATE opportunities SET decision=? WHERE uid=? AND decision='undecided'", (new_decision, uid))
            if cur.rowcount == 1:
                c.execute("INSERT INTO audit_log (event, uid, details) VALUES (?,?,?)", ("decision", uid, new_decision))
                return True
            return False
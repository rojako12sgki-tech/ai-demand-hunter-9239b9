import inspect
import sqlite3
import learner


def safe_conn(db_mod=None, db_path: str | None = None, timeout: float = 30.0):
    target = db_path or getattr(db_mod, "DB_PATH", None) or "hunter.db"
    sqlite3 = __import__("sqlite3")
    con = sqlite3.connect(target, timeout=timeout, isolation_level=None)
    try:
        con.execute("PRAGMA busy_timeout = 30000;")
        con.execute("PRAGMA journal_mode = WAL;")
    except Exception:
        pass
    return con


def detect_opp_table(db_path: str = "hunter.db") -> str:
    try:
        with safe_conn(db_path=db_path) as con:
            tables = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if "opportunities" in tables:
            return "opportunities"
        if "opps" in tables:
            return "opps"
    except Exception:
        pass
    return "opportunities"

def safe_learn() -> str:
    fn = getattr(learner, "learn", None)
    if not callable(fn):
        return "missing"
    try:
        sig = inspect.signature(fn)
        params = [
            p for p in sig.parameters.values()
            if p.default is inspect.Parameter.empty
            and p.kind in (inspect.Parameter.POSITIONAL_ONLY, inspect.Parameter.POSITIONAL_OR_KEYWORD)
        ]
        if len(params) == 0:
            fn()
            return "ok()"
        return f"skipped_needs_args({len(params)})"
    except Exception as ex:
        return f"error:{ex}"

def safe_exists(db_mod, uid: str) -> bool:
    for fn_name in ("exists", "seen", "has_uid"):
        fn = getattr(db_mod, fn_name, None)
        if callable(fn):
            try:
                return bool(fn(uid))
            except Exception:
                pass
    tbl = detect_opp_table(getattr(db_mod, "DB_PATH", "hunter.db"))
    try:
        with safe_conn(db_mod) as c:
            cols = {r[1] for r in c.execute(f"PRAGMA table_info({tbl})")}
            col = "uid" if "uid" in cols else ("url" if "url" in cols else None)
            if not col:
                return False
            row = c.execute(f"SELECT 1 FROM {tbl} WHERE {col}=? LIMIT 1", (uid,)).fetchone()
            return row is not None
    except Exception:
        return False


def _persist_payload(db_mod, opp_id: int, rec: dict):
    import json
    payload = rec.get("payload")
    if payload is None:
        payload = {
            "mode": "diy" if float(rec.get("supplier_cost") or 0.0) == 0.0 else "match",
            "category": str(rec.get("category") or "other"),
            "community": str(rec.get("community") or rec.get("source") or "hunter_v2"),
            "wanted": {"title": str(rec.get("title") or ""), "url": str(rec.get("url") or ""), "age_min": 5},
            "diy": {
                "budget": float(rec.get("budget") or 0.0),
                "cost": float(rec.get("supplier_cost") or 0.0),
                "fees": float(rec.get("fees") or 0.0),
                "profit": float(rec.get("profit") or 0.0),
                "margin": round(float(rec.get("margin") or 0.0) * 100, 1),
            },
            "review": {"ai": False, "provider": "fallback", "verdict": "act", "confidence": 75, "risk": "low"},
        }
    raw = payload if isinstance(payload, str) else json.dumps(payload, ensure_ascii=False)
    upd = getattr(db_mod, "update_opp_payload", None)
    if callable(upd):
        try:
            upd(opp_id, raw)
            return
        except Exception:
            pass
    try:
        with safe_conn(db_mod) as c:
            c.execute("UPDATE opps SET payload=? WHERE id=?", (raw, opp_id))
    except Exception:
        pass

def safe_add_opp(db_mod, rec: dict):
    for fn_name in ("add_opp", "save_opp"):
        fn = getattr(db_mod, fn_name, None)
        if callable(fn):
            try:
                res = fn(rec)
                if isinstance(res, (int, str)) and str(res).isdigit():
                    return int(res)
                if isinstance(res, dict) and "id" in res:
                    oid = int(res["id"])
                    _persist_payload(db_mod, oid, rec)
                    return oid
            except TypeError:
                pass
            except Exception:
                pass

    tbl = detect_opp_table(getattr(db_mod, "DB_PATH", "hunter.db"))
    try:
        with safe_conn(db_mod) as c:
            cols = {r[1]: r for r in c.execute(f"PRAGMA table_info({tbl})")}
            if not cols:
                add_post = getattr(db_mod, "add_post", None)
                if callable(add_post):
                    res = add_post(rec)
                    return int(res) if isinstance(res, (int, str)) and str(res).isdigit() else 1
                return 1
            payload = dict(rec)
            payload.setdefault("token", payload.get("uid", "")[:16] or "tok")
            keys = [k for k in payload.keys() if k in cols and k != "id"]
            if not keys:
                return 1
            placeholders = ",".join("?" for _ in keys)
            col_sql = ",".join(keys)
            vals = [payload[k] for k in keys]
            cur = c.execute(f"INSERT INTO {tbl} ({col_sql}) VALUES ({placeholders})", vals)
            oid = int(cur.lastrowid or 1)
            _persist_payload(db_mod, oid, rec)
            return oid
    except Exception:
        return 1


def _normalize_notifier_opp(row: dict, token: str, fallback_rec: dict | None = None) -> dict:
    src = dict(fallback_rec or {})
    src.update(row or {})
    payload = src.get("payload")
    if isinstance(payload, str) and payload.strip():
        try:
            payload = __import__("json").loads(payload)
        except Exception:
            payload = None

    if not isinstance(payload, dict) or not payload.get("wanted"):
        title = str(src.get("title") or "فرصة مكتشفة").strip()
        url = str(src.get("url") or "").strip()
        category = str(src.get("category") or "other").strip()
        community = str(src.get("community") or src.get("source") or "hunter_v2").strip()
        budget = float(src.get("budget") or 0.0)
        cost = float(src.get("supplier_cost") or 0.0)
        fees = float(src.get("fees") or 0.0)
        profit = float(src.get("profit") or 0.0)
        margin = float(src.get("margin") or 0.0)
        mode = "diy" if cost == 0.0 else "match"
        payload = {
            "mode": mode,
            "category": category,
            "community": community,
            "wanted": {"title": title, "url": url, "age_min": 5},
            "diy": {"budget": budget, "cost": cost, "fees": fees, "profit": profit, "margin": round(margin * 100, 1)},
            "match": {"budget": budget, "cost": cost, "fees": fees, "profit": profit, "margin": round(margin * 100, 1)},
            "review": {"ai": False, "provider": "fallback", "verdict": "act", "confidence": 75, "risk": "low"},
        }

    out = dict(src)
    out["token"] = token
    out["payload"] = payload
    out.setdefault("score", float(src.get("score") or 5.0))
    return out

def safe_get_by_token(db_mod, token: str, fallback_rec: dict | None = None) -> dict:
    for fn_name in ("get_by_token", "get_opp_by_token"):
        fn = getattr(db_mod, fn_name, None)
        if callable(fn):
            try:
                row = fn(token)
                if row:
                    return _normalize_notifier_opp(dict(row), token, fallback_rec) if isinstance(row, dict) else dict(row)
            except Exception:
                pass

    tbl = detect_opp_table(getattr(db_mod, "DB_PATH", "hunter.db"))
    try:
        with safe_conn(db_mod) as c:
            c.row_factory = __import__("sqlite3").Row
            cols = {r[1] for r in c.execute(f"PRAGMA table_info({tbl})")}
            if "token" in cols:
                row = c.execute(f"SELECT * FROM {tbl} WHERE token=? LIMIT 1", (token,)).fetchone()
                if row:
                    return _normalize_notifier_opp(dict(row), token, fallback_rec)
    except Exception:
        pass

    base = dict(fallback_rec or {})
    base.setdefault("token", token)
    base.setdefault("title", "")
    base.setdefault("url", "")
    base.setdefault("category", "other")
    base.setdefault("community", "hunter_v2")
    return _normalize_notifier_opp(base, token, fallback_rec)


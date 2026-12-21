import json, sqlite3, time, secrets
from config import DB_PATH, HARD_CAP_USD

SCHEMA = """
CREATE TABLE IF NOT EXISTS posts(id INTEGER PRIMARY KEY AUTOINCREMENT, uid TEXT UNIQUE, source TEXT, community TEXT,
 title TEXT, body TEXT, url TEXT, author TEXT, ts REAL, fetched REAL, kind TEXT, category TEXT, pmin REAL, pmax REAL,
 tokens TEXT, flags TEXT);
CREATE INDEX IF NOT EXISTS ix_posts_kind ON posts(kind, ts);
CREATE TABLE IF NOT EXISTS opps(id INTEGER PRIMARY KEY AUTOINCREMENT, okey TEXT UNIQUE, kind TEXT, post_id INTEGER,
 other_id INTEGER, score REAL, profit REAL, payload TEXT, status TEXT DEFAULT 'new', created REAL, notified REAL, token TEXT);
CREATE TABLE IF NOT EXISTS decisions(id INTEGER PRIMARY KEY AUTOINCREMENT, opp_id INTEGER, decision TEXT, note TEXT, ts REAL);
CREATE TABLE IF NOT EXISTS ledger(id INTEGER PRIMARY KEY AUTOINCREMENT, opp_id INTEGER, kind TEXT, amount REAL, note TEXT, ts REAL);
CREATE TABLE IF NOT EXISTS weights(key TEXT PRIMARY KEY, w REAL);
CREATE TABLE IF NOT EXISTS kv(k TEXT PRIMARY KEY, v TEXT);
CREATE TABLE IF NOT EXISTS src_stats(name TEXT PRIMARY KEY, ok INTEGER DEFAULT 0, fail INTEGER DEFAULT 0,
 items INTEGER DEFAULT 0, opps INTEGER DEFAULT 0, last_ok REAL, last_err TEXT);
CREATE TABLE IF NOT EXISTS dead_subs(name TEXT PRIMARY KEY, ts REAL);
CREATE TABLE IF NOT EXISTS notif_log(id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL, kind TEXT);
"""


def _run(sql, args=(), mode="exec"):
    c = sqlite3.connect(DB_PATH, timeout=30)
    c.row_factory = sqlite3.Row
    try:
        cur = c.execute(sql, args)
        if mode == "one":
            r = cur.fetchone()
        elif mode == "all":
            r = cur.fetchall()
        else:
            r = cur.lastrowid
        c.commit()
        return r
    finally:
        c.close()


def init():
    c = sqlite3.connect(DB_PATH, timeout=30)
    try:
        c.executescript(SCHEMA)
        c.commit()
    finally:
        c.close()


def post_exists(uid):
    return _run("SELECT 1 FROM posts WHERE uid=?", (uid,), "one") is not None


def title_exists(title):
    return _run("SELECT 1 FROM posts WHERE lower(title)=? LIMIT 1", (title.lower(),), "one") is not None


def add_post(d):
    cols = ",".join(d)
    q = ",".join("?" * len(d))
    return _run(f"INSERT OR IGNORE INTO posts({cols}) VALUES({q})", list(d.values()))


def get_post(pid):
    r = _run("SELECT * FROM posts WHERE id=?", (pid,), "one")
    return dict(r) if r else None


def pool(kind, since_ts):
    return [dict(r) for r in _run("SELECT * FROM posts WHERE kind=? AND ts>=? ORDER BY ts DESC", (kind, since_ts), "all")]


def cleanup(hours=72):
    _run("DELETE FROM posts WHERE fetched<?", (time.time() - hours * 3600,))


def save_opp(okey, kind, post_id, other_id, score, profit, payload):
    if _run("SELECT 1 FROM opps WHERE okey=?", (okey,), "one"):
        return None
    return _run("INSERT INTO opps(okey,kind,post_id,other_id,score,profit,payload,created,token) VALUES(?,?,?,?,?,?,?,?,?)",
                (okey, kind, post_id, other_id, score, profit, json.dumps(payload, ensure_ascii=False), time.time(), secrets.token_urlsafe(8)))


def update_opp_payload(oid, score, profit, payload):
    _run("UPDATE opps SET score=?, profit=?, payload=? WHERE id=?", (score, profit, json.dumps(payload, ensure_ascii=False), oid))


def get_opp(oid):
    r = _run("SELECT * FROM opps WHERE id=?", (oid,), "one")
    if not r:
        return None
    d = dict(r)
    d["payload"] = json.loads(d["payload"])
    return d


def recent_opps(n=50, only_notified=False):
    sql = "SELECT * FROM opps " + ("WHERE notified IS NOT NULL " if only_notified else "") + "ORDER BY id DESC LIMIT ?"
    out = []
    for r in _run(sql, (n,), "all"):
        d = dict(r)
        d["payload"] = json.loads(d["payload"])
        out.append(d)
    return out


def set_notified(oid):
    _run("UPDATE opps SET notified=? WHERE id=?", (time.time(), oid))


def log_notif(kind):
    _run("INSERT INTO notif_log(ts,kind) VALUES(?,?)", (time.time(), kind))


def notif_count_today(kind=None):
    since = time.time() - 24 * 3600
    if kind:
        r = _run("SELECT COUNT(*) n FROM notif_log WHERE ts>=? AND kind=?", (since, kind), "one")
    else:
        r = _run("SELECT COUNT(*) n FROM notif_log WHERE ts>=?", (since,), "one")
    return r["n"]


def get_weights():
    return {r["key"]: r["w"] for r in _run("SELECT * FROM weights", (), "all")}


def set_weight(key, w):
    _run("INSERT INTO weights(key,w) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET w=excluded.w", (key, w))


def decide(oid, decision, note=""):
    _run("INSERT INTO decisions(opp_id,decision,note,ts) VALUES(?,?,?,?)", (oid, decision, note, time.time()))
    _run("UPDATE opps SET status=? WHERE id=?", (decision, oid))


def decisions_joined():
    out = []
    for r in _run("SELECT d.decision, o.payload FROM decisions d JOIN opps o ON o.id=d.opp_id", (), "all"):
        out.append((r["decision"], json.loads(r["payload"])))
    return out


def balance():
    r = _run("SELECT COALESCE(SUM(CASE WHEN kind='income' THEN amount ELSE -amount END),0) b FROM ledger", (), "one")
    return HARD_CAP_USD + r["b"]


def spend(opp_id, amount, note):
    o = _run("SELECT status FROM opps WHERE id=?", (opp_id,), "one")
    if not o or o["status"] != "approved":
        raise PermissionError("لا إنفاق دون موافقة")
    if amount <= 0 or amount > balance():
        raise PermissionError("المبلغ يتجاوز الرصيد/السقف")
    _run("INSERT INTO ledger(opp_id,kind,amount,note,ts) VALUES(?,?,?,?,?)", (opp_id, "expense", amount, note, time.time()))


def income(opp_id, amount, note):
    _run("INSERT INTO ledger(opp_id,kind,amount,note,ts) VALUES(?,?,?,?,?)", (opp_id, "income", amount, note, time.time()))


def stat_ok(name, items):
    _run("INSERT INTO src_stats(name,ok,items,last_ok) VALUES(?,1,?,?) ON CONFLICT(name) DO UPDATE SET ok=ok+1, items=items+?, last_ok=?",
         (name, items, time.time(), items, time.time()))


def stat_fail(name, err):
    _run("INSERT INTO src_stats(name,fail,last_err) VALUES(?,1,?) ON CONFLICT(name) DO UPDATE SET fail=fail+1, last_err=?",
         (name, str(err)[:200], str(err)[:200]))


def stat_opp(name):
    _run("INSERT INTO src_stats(name,opps) VALUES(?,1) ON CONFLICT(name) DO UPDATE SET opps=opps+1", (name,))


def all_stats():
    return [dict(r) for r in _run("SELECT * FROM src_stats ORDER BY opps DESC, items DESC", (), "all")]


def add_dead(sub):
    _run("INSERT OR REPLACE INTO dead_subs(name,ts) VALUES(?,?)", (sub.lower(), time.time()))


def dead_subs():
    return {r["name"] for r in _run("SELECT name FROM dead_subs", (), "all")}


def kv_get(k, d=None):
    r = _run("SELECT v FROM kv WHERE k=?", (k,), "one")
    return r["v"] if r else d


def kv_set(k, v):
    _run("INSERT INTO kv(k,v) VALUES(?,?) ON CONFLICT(k) DO UPDATE SET v=excluded.v", (k, str(v)))


def report():
    inc = _run("SELECT COALESCE(SUM(amount),0) s FROM ledger WHERE kind='income'", (), "one")["s"]
    exp = _run("SELECT COALESCE(SUM(amount),0) s FROM ledger WHERE kind='expense'", (), "one")["s"]
    return {"posts": _run("SELECT COUNT(*) n FROM posts", (), "one")["n"],
            "opportunities": _run("SELECT COUNT(*) n FROM opps", (), "one")["n"],
            "notified": _run("SELECT COUNT(*) n FROM opps WHERE notified IS NOT NULL", (), "one")["n"],
            "income": inc, "expenses": exp, "balance": balance()}


def rank_communities(hours=72):
    since = time.time() - hours * 3600
    rows = _run("SELECT community, COUNT(*) n, SUM(CASE WHEN pmax IS NOT NULL OR pmin IS NOT NULL THEN 1 ELSE 0 END) priced, "
                "SUM(CASE WHEN kind='wanted' THEN 1 ELSE 0 END) w, SUM(CASE WHEN kind='offer' THEN 1 ELSE 0 END) o "
                "FROM posts WHERE fetched>=? GROUP BY community ORDER BY priced DESC, n DESC", (since,), "all")
    return [dict(r) for r in rows]

import json, logging, logging.handlers, os, sys, time, random, urllib.error
from concurrent.futures import ThreadPoolExecutor
import db, sources, analyzer, agent, notifier, learner, dashboard, llm
from config import (BASE, MAX_AGE_H, OFFER_MAX_AGE_H, NOTIFY_MIN_SCORE, SKILLS, WORKERS, NTFY_TOPIC, MAX_ALERTS_PER_RUN)

log = logging.getLogger("main")


def setup_logging():
    fmt = logging.Formatter("%(asctime)s %(levelname)s %(message)s", "%H:%M:%S")
    root = logging.getLogger()
    root.setLevel(logging.INFO)
    sh = logging.StreamHandler()
    sh.setFormatter(fmt)
    fh = logging.handlers.RotatingFileHandler(os.path.join(BASE, "hunter.log"), maxBytes=1_000_000, backupCount=2, encoding="utf-8")
    fh.setFormatter(fmt)
    root.addHandler(sh)
    root.addHandler(fh)


def ingest(items, src_cat):
    now = time.time()
    new = []
    for it in items:
        ts = it.get("ts")
        if not ts or ts > now + 900:
            continue
        text = it["title"] + " " + it.get("body", "")
        if analyzer.blocked(text):
            continue
        uid = it.get("uid") or it.get("url")
        if not uid or db.post_exists(uid):
            continue
        if db.title_exists(it["title"]):
            continue
        info = analyzer.classify(it, src_cat)
        limit = OFFER_MAX_AGE_H if info["kind"] == "offer" else MAX_AGE_H
        if now - ts > limit * 3600:
            continue
        pid = db.add_post({"uid": uid, "source": it.get("source", ""), "community": it.get("community", ""),
                           "title": it["title"][:300], "body": it.get("body", "")[:1500], "url": it.get("url", ""),
                           "author": it.get("author", ""), "ts": ts, "fetched": now, **info})
        if pid:
            new.append(pid)
    return new


def candidates(post_ids):
    weights = db.get_weights()
    now = time.time()
    out = []
    for pid in post_ids:
        p = db.get_post(pid)
        if not p:
            continue
        if p["kind"] == "wanted":
            r = analyzer.eval_wanted(p, db.pool("offer", now - OFFER_MAX_AGE_H * 3600), weights)
            if r:
                out.append(r)
        elif p["kind"] == "offer":
            out.extend(analyzer.eval_offer(p, db.pool("wanted", now - MAX_AGE_H * 3600), weights))
        elif p["kind"] in ("free", "bounty"):
            out.append(analyzer.eval_free(p, weights))
    out.sort(key=lambda r: -r["score"])
    return out


def handle(cands):
    sent = 0
    for c in cands:
        if sent >= MAX_ALERTS_PER_RUN:
            break
        if c["score"] < NOTIFY_MIN_SCORE * 0.6:
            continue
        oid = db.save_opp(c["okey"], c["kind"], c["post_id"], c["other_id"], c["score"], c["profit"], c["payload"])
        if not oid:
            continue
        pay = c["payload"]
        rv = agent.review(pay, SKILLS)
        pay["review"] = rv
        if rv["verdict"] == "skip" or (rv["risk"] == "high" and not rv["ai"]):
            db.update_opp_payload(oid, c["score"], c["profit"], pay)
            db.decide(oid, "skipped", "auto: " + rv["verdict"])
            continue
        score = c["score"] * (0.5 + rv["confidence"] / 200) * (1.2 if rv["verdict"] == "act" else 1.0)
        pay["score"] = round(score, 2)
        db.update_opp_payload(oid, pay["score"], c["profit"], pay)
        if pay["score"] >= NOTIFY_MIN_SCORE:
            opp = db.get_opp(oid)
            if notifier.notify(opp):
                sent += 1
                db.stat_opp(db.get_post(c["post_id"])["source"])
                log.info("ALERT #%d %s score=%s", oid, pay["mode"], pay["score"])
    return sent


def process(items, src):
    ids = ingest(items, src.cat)
    sent = handle(candidates(ids)) if ids else 0
    return len(ids), sent


def daily_report():
    now = time.time()
    last = float(db.kv_get("last_rank", "0") or 0)
    if last == 0:
        db.kv_set("last_rank", now)
        return
    if now - last < 24 * 3600:
        return
    db.kv_set("last_rank", now)
    rows = db.rank_communities(72)
    seen = {r["community"].lower() for r in rows}
    cfg = json.load(open(os.path.join(BASE, "sources.json"), encoding="utf-8"))
    configured = [s for g in cfg.get("reddit", []) for s in g["subs"]]
    silent = [s for s in configured if "r/" + s.lower() not in seen]
    lines = ["أفضل المصادر (آخر 72 ساعة): منشورات | بسعر | طلبات | عروض"]
    for r in rows[:10]:
        lines.append(f"• {r['community']}: {r['n']} | {r['priced']} | {r['w']} | {r['o']}")
    lines.append(f"بلا منشورات حديثة ({len(silent)}): " + ", ".join(silent[:25]))
    notifier.send("📊 تقرير المصادر اليومي", "\n".join(lines)[:3800], 2)


def health_alert(ok_n, fail_n, last_err):
    if fail_n and ok_n == 0 and time.time() - float(db.kv_get("last_health", "0") or 0) > 6 * 3600:
        db.kv_set("last_health", time.time())
        notifier.send("⚠ المصادر لا تستجيب", f"فشلت كل المصادر ({fail_n}). آخر خطأ: {last_err}. إن تكرر ذلك فقد يحجب Reddit عنوان الخادم.", 4)


def run(once=False):
    db.init()
    srcs = sources.load()
    total = sources.count_total()
    log.info("sources: %d groups/feeds covering %d communities | AI providers: %s | ntfy: %s",
             len(srcs), total, [p.name for p in llm.providers()] or "none (rules mode)", "OK" if NTFY_TOPIC else "MISSING")
    pool = ThreadPoolExecutor(max_workers=WORKERS)
    running = {}
    last_dash = last_learn = last_clean = 0.0
    if once:
        for s in srcs:
            s.next_due = 0
    stats_new = stats_sent = 0
    ok_n = fail_n = 0
    last_err = ""
    while True:
        now = time.time()
        for s in srcs:
            if not s.disabled and s.next_due <= now and s.name not in running:
                running[s.name] = (s, pool.submit(sources.fetch_source, s))
        for name in list(running):
            s, f = running[name]
            if not f.done():
                continue
            del running[name]
            now = time.time()
            try:
                items, dead = f.result()
                s.fails = 0
                ok_n += 1
                s.next_due = now + s.every * random.uniform(0.9, 1.1)
                for d in dead:
                    db.add_dead(d)
                    log.info("dead subreddit removed: r/%s", d)
                    s.subs = [x for x in s.subs if x.lower() != d.lower()]
                if s.kind == "reddit" and not s.subs:
                    s.disabled = True
                db.stat_ok(s.name, len(items))
                n, sent = process(items, s)
                stats_new += n
                stats_sent += sent
            except urllib.error.HTTPError as e:
                s.fails += 1
                fail_n += 1
                last_err = f"HTTP {e.code}"
                s.next_due = now + min(900, s.every * (2 ** min(s.fails, 4)))
                db.stat_fail(s.name, f"HTTP {e.code}")
                log.warning("%s -> HTTP %s (retry in %ds)", s.name, e.code, s.next_due - now)
            except Exception as ex:
                s.fails += 1
                fail_n += 1
                last_err = type(ex).__name__
                s.next_due = now + min(900, s.every * (2 ** min(s.fails, 4)))
                db.stat_fail(s.name, type(ex).__name__ + ": " + str(ex))
                log.warning("%s failed: %s", s.name, type(ex).__name__)
            if s.fails >= 40:
                s.disabled = True
                log.warning("%s disabled after repeated failures", s.name)
        now = time.time()
        if now - last_dash > 60:
            last_dash = now
            try:
                dashboard.write()
            except Exception:
                log.exception("dashboard")
        if now - last_learn > 3600:
            last_learn = now
            try:
                learner.learn()
            except Exception:
                log.exception("learner")
        if now - last_clean > 3600:
            last_clean = now
            db.cleanup()
        if once and not running and all(s.next_due > now or s.disabled for s in srcs):
            dashboard.write()
            for fn in (lambda: daily_report(), lambda: health_alert(ok_n, fail_n, last_err)):
                try:
                    fn()
                except Exception:
                    log.exception("report")
            log.info("done: new posts=%d alerts=%d report=%s", stats_new, stats_sent, db.report())
            return
        time.sleep(2)


if __name__ == "__main__":
    setup_logging()
    try:
        run(once="--once" in sys.argv)
    except KeyboardInterrupt:
        log.info("stopped")

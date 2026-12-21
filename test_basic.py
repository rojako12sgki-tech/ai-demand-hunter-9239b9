import os, sys, tempfile, time, json, urllib.error, io
os.environ["HUNTER_DB"] = os.path.join(tempfile.mkdtemp(), "t.db")
os.environ["NTFY_TOPIC"] = "test-topic"
os.environ["GROQ_API_KEY"] = "k1"
os.environ["GEMINI_API_KEY"] = "k2"
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import config, db, analyzer, sources, llm, agent, notifier, main

db.init()
ok = 0


def check(cond, name):
    global ok
    if not cond:
        raise SystemExit("FAIL: " + name)
    ok += 1


check(analyzer.prices("Need a logo, budget $15 max") == [15.0], "prices")
check(analyzer.prices("logo design 5$") == [5.0], "prices2")
check(analyzer.detect_kind("[HIRING] Python scraper $20", "") == "wanted", "kind wanted")
check(analyzer.detect_kind("[FOR HIRE] logo design $5", "") == "offer", "kind offer")
check(analyzer.detect_kind("Free lifetime license giveaway", "") in ("free", "bounty"), "kind free")
check(analyzer.blocked("need someone to hack into account"), "blocked")
check(not analyzer.blocked("need python script for excel"), "not blocked")
check(sources.count_total() >= 70, "sources count")

atom = b"""<?xml version="1.0"?><feed xmlns="http://www.w3.org/2005/Atom"><entry><id>t3_a</id>
<title>[HIRING] Need a logo designer, $20</title><link rel="alternate" href="https://reddit.com/r/forhire/a"/>
<updated>%s</updated><category term="forhire" label="r/forhire"/><author><name>/u/buyer</name></author>
<content type="html">&lt;p&gt;Need logo design for my shop submitted by /u/buyer&lt;/p&gt;</content></entry></feed>""" % \
    time.strftime("%Y-%m-%dT%H:%M:%S+00:00", time.gmtime(time.time() - 600)).encode()
items = sources.parse_feed(atom)
check(len(items) == 1 and items[0]["community"] == "r/forhire" and items[0]["author"] == "buyer" and items[0]["ts"], "parse atom")
rss = b"""<rss><channel><item><title>x</title><link>http://a/b</link><guid>g1</guid><pubDate>Mon, 21 Dec 2026 10:00:00 GMT</pubDate></item></channel></rss>"""
check(sources.parse_feed(rss)[0]["uid"] == "g1", "parse rss")

now = time.time()
offer = {"uid": "o1", "source": "s", "community": "r/slavelabour", "title": "[OFFER] I will design a logo for $5", "body": "",
         "url": "http://o", "author": "seller", "ts": now - 3600, "fetched": now}
wanted = {"uid": "w1", "source": "s", "community": "r/forhire", "title": "[HIRING] Need a logo designer, $20", "body": "logo design for my shop",
          "url": "http://w", "author": "buyer", "ts": now - 600, "fetched": now}
n1 = main.ingest([dict(offer)], "market")
n2 = main.ingest([dict(wanted)], "market")
check(len(n1) == 1 and len(n2) == 1, "ingest")
check(main.ingest([dict(offer)], "market") == [], "dedupe")
old = dict(wanted, uid="w2", ts=now - 8 * 3600)
check(main.ingest([old], "market") == [], "freshness filter")
bad = dict(wanted, uid="w3", title="[HIRING] hack into account $50")
check(main.ingest([bad], "market") == [], "blocked filter")

c = main.candidates(n2)
check(c and c[0]["kind"] == "match" and c[0]["profit"] > 10, "match found")

def all_fail(p, msgs, mt):
    raise urllib.error.HTTPError("u", 500, "e", {}, io.BytesIO(b""))
llm._call = all_fail
sent = []
notifier.send = lambda title, msg, prio=3, click=None, actions=None, tags=None: sent.append((title, msg)) or True
sent_n = main.handle(c)
check(sent_n == 1 and "وساطة" in sent[0][1] and len(sent[0][1].encode()) <= 4096, "notify without AI")

for _p in llm.providers():
    _p.cooldown_until = 0.0
    _p.disabled = False
calls = {"n": 0}
def fake_call(p, msgs, mt):
    calls["n"] += 1
    if p.name == "groq":
        raise urllib.error.HTTPError("u", 429, "limit", {}, io.BytesIO(b"daily quota"))
    return 'noise {"verdict":"act","confidence":80,"risk":"low","reason_ar":"جيد","counter_ar":"قد يؤخذ","unknowns_ar":["أ"],"steps_ar":["ب"]}'
llm._call = fake_call
llm.providers()[0].gap = 0
llm.providers()[1].gap = 0
rv = agent.review(c[0]["payload"], config.SKILLS)
check(rv["ai"] and rv["verdict"] == "act" and llm.providers()[0].cooldown_until > time.time(), "llm failover")
llm._call = all_fail
for _p in llm.providers():
    _p.cooldown_until = 0.0
rv2 = agent.review(c[0]["payload"], config.SKILLS)
check(not rv2["ai"], "all AI down -> rules")

oid = db.save_opp("t1", "diy", 1, None, 5, 5, c[0]["payload"])
try:
    db.spend(oid, 0.5, "x")
    raise SystemExit("FAIL: spend without approval")
except PermissionError:
    ok += 1
db.decide(oid, "approved")
db.spend(oid, 0.5, "ok")
try:
    db.spend(oid, 0.6, "x")
    raise SystemExit("FAIL: cap")
except PermissionError:
    ok += 1
check(db.rank_communities(72) and db.rank_communities(72)[0]["n"] >= 1, "rank")
import dashboard
dashboard.write()
check(os.path.exists(os.path.join(config.BASE, "dashboard.html")), "dashboard")
print("ALL TESTS PASSED (%d checks)" % ok)

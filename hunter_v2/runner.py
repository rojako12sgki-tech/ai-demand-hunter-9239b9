import argparse
from collections import Counter
import logging
from . import collector, analysis, economics, critic, network, storage, learning
from .settings import COUNTRY

def main():
    p = argparse.ArgumentParser(description="AI Demand Hunter v2.0")
    act = p.add_mutually_exclusive_group(required=True)
    act.add_argument("--once", action="store_true")
    act.add_argument("--list", action="store_true")
    act.add_argument("--report", action="store_true")
    act.add_argument("--sources", action="store_true")
    act.add_argument("--network", action="store_true")
    act.add_argument("--approve", metavar="UID")
    act.add_argument("--reject", metavar="UID")
    p.add_argument("--limit", type=int, default=30)
    args = p.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    storage.init()

    if args.once:
        items, stats = collector.fetch()
        for name, st in stats.items():
            storage.update_source(name, st["ok"], st["count"], st["error"])
        inserted = 0
        for item in items:
            a = analysis.examine(item, COUNTRY)
            if a["eligibility"] == "excluded":
                continue
            ec = economics.evaluate(a["potential_usd"])
            cr = critic.review(item, a, ec)
            sc = economics.score(ec["expected_profit_usd"] or 0.0, cr["confidence"], 0.5, 0.5, 0.5)
            merged = {**a, "net_profit_usd": ec["net_profit_usd"], "confidence": cr["confidence"],
                      "score": sc, "verdict": cr["verdict"], "missing": cr["missing"]}
            inserted += storage.record(item, merged)
        print(f"Fetched={len(items)}, new_saved={inserted}, auto_spend_usd=0.0")
        print("Sources:", stats)
    elif args.list:
        for r in storage.rows(limit=args.limit):
            print(f"{r['score']:.3f} | {r['eligibility']} | {r['opp_type']} | {r['decision']} | {r['title'][:55]} | {r['url']}")
    elif args.sources:
        for s in storage.list_sources():
            print(f"{s['name']} | score={s['score']} | ok={s['ok_runs']} fail={s['fail_runs']} last={s['last_count']} err={s['last_error']}")
    elif args.network:
        items = storage.rows(limit=100)
        edges = network.related_pairs(items)
        print(f"Edges={len(edges)}")
        for a, b, common in edges[:15]:
            print(f"{a[:40]} <-> {b[:40]} | shared={common}")
    elif args.report:
        items = storage.rows(limit=500)
        print("TOTAL_SAVED=", len(items))
        print("ELIGIBILITY=", dict(Counter(x["eligibility"] for x in items)))
        print("TYPE=", dict(Counter(x["opp_type"] for x in items)))
        print("VERDICT=", dict(Counter(x["verdict"] for x in items)))
        print("FEEDBACK=", learning.summarize_feedback(items))
    else:
        uid = args.approve if args.approve is not None else args.reject
        decision = "approved_for_review" if args.approve is not None else "rejected"
        ok = storage.decide(uid, decision)
        print("Recorded decision" if ok else "Not found or already decided")

if __name__ == "__main__":
    main()
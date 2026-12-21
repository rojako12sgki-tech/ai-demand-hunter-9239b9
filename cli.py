import sys, json
import db, llm, dashboard, notifier, sources

db.init()
a = sys.argv[1:]
HELP = """الأوامر:
  report                    ملخص
  top [n]                   آخر الفرص
  show <id>                 تفاصيل فرصة
  mark <id> good|bad        تقييمك للفرصة (يتعلم منه البوت)
  mark <id> won <usd>       سجّل ربحًا فعليًا
  approve <id> | reject <id>
  spend <id> <usd> <note>   إنفاق (يتطلب approve، وسقفه 1$)
  sources                   صحة المصادر
  rank                      ترتيب المجتمعات حسب النشاط (آخر 72 ساعة)
  llm                       حالة مزوّدي الذكاء الاصطناعي
  dashboard                 أنشئ dashboard.html و opportunities.csv
  ntfy-test                 اختبار الإشعار"""
if not a:
    print(HELP)
elif a[0] == "report":
    print(db.report())
elif a[0] == "top":
    for o in db.recent_opps(int(a[1]) if len(a) > 1 else 15):
        p = o["payload"]
        print(o["id"], o["status"], p["mode"], p["score"], "$%s" % o["profit"], p["category"], "|", p["wanted"]["title"][:70])
elif a[0] == "show":
    print(json.dumps(db.get_opp(int(a[1])), ensure_ascii=False, indent=1))
elif a[0] == "mark":
    oid, d = int(a[1]), a[2]
    if d == "won":
        db.income(oid, float(a[3]), "won")
    db.decide(oid, d, " ".join(a[3:]))
    print("OK")
elif a[0] in ("approve", "reject"):
    db.decide(int(a[1]), "approved" if a[0] == "approve" else "rejected")
    print("OK")
elif a[0] == "spend":
    db.spend(int(a[1]), float(a[2]), " ".join(a[3:]))
    print("OK", db.report())
elif a[0] == "sources":
    for s in db.all_stats()[:80]:
        print(s["name"], "ok", s["ok"], "fail", s["fail"], "items", s["items"], "alerts", s["opps"], s["last_err"] or "")
elif a[0] == "rank":
    for r in db.rank_communities(72):
        print(r["community"], "posts", r["n"], "priced", r["priced"], "wanted", r["w"], "offers", r["o"])
elif a[0] == "llm":
    rows = llm.status()
    print(rows if rows else "لا توجد مفاتيح AI؛ يعمل بالقواعد فقط")
elif a[0] == "dashboard":
    dashboard.write()
    print("dashboard.html و opportunities.csv جاهزان")
elif a[0] == "ntfy-test":
    print("تم" if notifier.send("✅ AI Demand Hunter", "نجح الاختبار: التنبيهات تعمل على هاتفك.", 3) else "فشل الإرسال: تحقق من NTFY_TOPIC والإنترنت")
else:
    print(HELP)

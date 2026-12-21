import csv, html, os, time
import db, llm
from config import BASE


def _fmt_ts(t):
    return time.strftime("%Y-%m-%d %H:%M", time.localtime(t)) if t else ""


def write():
    opps = db.recent_opps(150)
    rows = []
    for o in opps:
        p = o["payload"]
        w = p["wanted"]
        n = p.get("match") if p["mode"] == "match" else (p.get("diy") or {})
        rv = p.get("review", {})
        rows.append("<tr><td>%d</td><td>%s</td><td>%s</td><td>%s</td><td>%s</td><td>$%s</td><td>$%s</td><td>%s%%</td><td>%s</td><td>%s</td>"
                    "<td><a href='%s'>طلب</a> %s</td></tr>" % (
                        o["id"], p["score"], p["mode"], html.escape(p["category"]), html.escape(p["community"]),
                        (n or {}).get("budget", p.get("value", "")), (n or {}).get("profit", ""), rv.get("confidence", ""),
                        html.escape(rv.get("risk", "")), html.escape(w["title"][:90]), html.escape(w["url"]),
                        ("<a href='%s'>عرض</a>" % html.escape(p["offer"]["url"])) if p.get("offer") else ""))
    srows = "".join("<tr><td>%s</td><td>%d</td><td>%d</td><td>%d</td><td>%d</td><td>%s</td></tr>" % (
        html.escape(s["name"]), s["ok"], s["fail"], s["items"], s["opps"], html.escape(s["last_err"] or ""))
        for s in db.all_stats()[:60])
    lrows = "".join("<tr><td>%s</td><td>%s</td><td>%s</td><td>%d</td></tr>" % (
        html.escape(r["name"]), html.escape(r["model"]), html.escape(r["state"]), r["calls"]) for r in llm.status())
    rep = db.report()
    page = ("<html dir='rtl'><head><meta charset='utf-8'><meta http-equiv='refresh' content='60'><title>AI Demand Hunter</title>"
            "<style>body{font-family:Arial;margin:20px}table{border-collapse:collapse;width:100%%;margin-bottom:24px}"
            "td,th{border:1px solid #ccc;padding:5px;font-size:13px}th{background:#eee}</style></head><body>"
            "<h2>AI Demand Hunter</h2><p>آخر تحديث: %s | منشورات: %d | فرص: %d | أُرسل: %d | الرصيد: $%.2f</p>"
            "<h3>الفرص</h3><table><tr><th>#</th><th>درجة</th><th>نوع</th><th>مجال</th><th>مجتمع</th><th>ميزانية</th><th>ربح</th>"
            "<th>ثقة</th><th>مخاطر</th><th>العنوان</th><th>روابط</th></tr>%s</table>"
            "<h3>مزوّدو الذكاء الاصطناعي</h3><table><tr><th>الاسم</th><th>النموذج</th><th>الحالة</th><th>طلبات</th></tr>%s</table>"
            "<h3>المصادر</h3><table><tr><th>المصدر</th><th>نجاح</th><th>فشل</th><th>عناصر</th><th>فرص</th><th>آخر خطأ</th></tr>%s</table>"
            "</body></html>") % (_fmt_ts(time.time()), rep["posts"], rep["opportunities"], rep["notified"], rep["balance"],
                                 "".join(rows), lrows or "<tr><td colspan=4>لا مفاتيح AI (وضع القواعد)</td></tr>", srows)
    with open(os.path.join(BASE, "dashboard.html"), "w", encoding="utf-8") as f:
        f.write(page)
    with open(os.path.join(BASE, "opportunities.csv"), "w", encoding="utf-8-sig", newline="") as f:
        wr = csv.writer(f)
        wr.writerow(["id", "created", "mode", "score", "profit", "category", "community", "request", "request_url", "offer", "offer_url", "status"])
        for o in opps:
            p = o["payload"]
            of = p.get("offer") or {}
            wr.writerow([o["id"], _fmt_ts(o["created"]), p["mode"], p["score"], o["profit"], p["category"], p["community"],
                         p["wanted"]["title"], p["wanted"]["url"], of.get("title", ""), of.get("url", ""), o["status"]])

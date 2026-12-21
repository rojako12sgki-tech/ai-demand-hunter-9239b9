import json, sys, time, urllib.request, urllib.error
import db
from config import NTFY_TOPIC, NTFY_SERVER, NTFY_DAILY_CAP, FREE_MAX_PER_DAY

KIND_AR = {"match": "وساطة: طلب ↔ عرض أرخص", "diy": "تنفيذ ذاتي لطلب مدفوع", "free": "مجاني / مكافأة"}
KIND_SHORT = {"match": "وساطة", "diy": "تنفيذ ذاتي", "free": "مجاني"}
RISK_AR = {"low": "منخفضة", "medium": "متوسطة", "high": "عالية"}
VERDICT_AR = {"act": "تحرّك الآن", "watch": "راقب", "skip": "تجاهل"}


def _age(m):
    return f"{m} د" if m < 90 else f"{m / 60:.1f} س"


def priority(score):
    return 5 if score >= 10 else 4 if score >= 4 else 3 if score >= 1.5 else 2


def build(opp):
    if isinstance(opp, dict):
        _pl = opp.get("payload")
        if isinstance(_pl, dict):
            _pl = dict(_pl)
            _sc = _pl.get("score")
            if _sc is None:
                _sc = opp.get("score", 0.0)
            try:
                _pl["score"] = float(_sc) if _sc is not None else 0.0
            except Exception:
                _pl["score"] = 0.0
            if not _pl.get("mode"):
                _pl["mode"] = opp.get("kind") or "opp"
            if not _pl.get("category"):
                _pl["category"] = opp.get("category") or "general"
            opp = dict(opp)
            opp["payload"] = _pl
    p = opp["payload"]
    rv = p.get("review", {})
    w = p["wanted"]
    n = p.get("match") if p["mode"] == "match" else p.get("diy")
    L = []
    L.append(KIND_AR[p["mode"]])
    L.append(f"⏱ منذ {_age(w['age_min'])}  |  📂 {p['category']}  |  🌐 {p['community']}")
    L.append("━━━━━━━━━━━━━━")
    if p["mode"] == "free":
        L.append(f"💰 القيمة المقدّرة: ${p.get('value', 0):.2f}")
    elif n:
        L.append("💰 الأرقام")
        L.append(f"• ميزانية الطلب: ${n['budget']:.2f}")
        L.append(f"• " + (f"سعر العرض: ${n['cost']:.2f}" if p["mode"] == "match" else "تكلفة المورد: $0 (تنفذه بنفسك)"))
        L.append(f"• الرسوم المقدّرة: ${n['fees']:.2f}")
        L.append(f"• الربح الصافي: ${n['profit']:.2f} ({n['margin']}%)")
        if p["mode"] == "match" and p.get("diy"):
            L.append(f"• لو نفّذته بنفسك: ${p['diy']['profit']:.2f}")
    L.append("━━━━━━━━━━━━━━")
    L.append("📌 الطلب" if p["mode"] != "free" else "📌 المنشور")
    L.append(w["title"])
    L.append(w["url"])
    if p.get("offer"):
        o = p["offer"]
        L.append("📦 العرض الأنسب")
        L.append(f"{o['title']} (${o['price']})")
        L.append(o["url"])
        for x in p.get("more_offers", []):
            L.append(f"+ بديل: {x['title'][:80]} (${x['price']}) {x['url']}")
    L.append("━━━━━━━━━━━━━━")
    who = ("AI: " + rv.get("provider", "")) if rv.get("ai") else "قواعد (بلا ذكاء اصطناعي)"
    L.append(f"🧠 التحليل [{who}]")
    L.append(f"• القرار: {VERDICT_AR.get(rv.get('verdict'), '-')}  |  الثقة: {rv.get('confidence', 0)}%  |  المخاطر: {RISK_AR.get(rv.get('risk'), '-')}")
    if rv.get("reason"):
        L.append(f"• السبب: {rv['reason']}")
    if rv.get("counter"):
        L.append(f"• الاعتراض: {rv['counter']}")
    if rv.get("unknowns"):
        L.append("• غير معروف: " + "، ".join(rv["unknowns"]))
    for i, s in enumerate(rv.get("steps", []), 1):
        L.append(f"  {i}) {s}")
    if p.get("flags"):
        L.append("⚠ تحذيرات: " + "، ".join(p["flags"]))
    L.append(f"🆔 #{opp.get("id", 0)}  |  الدرجة {p['score']}")
    msg = "\n".join(L)
    b = msg.encode("utf-8")
    if len(b) > 3900:
        msg = b[:3900].decode("utf-8", "ignore") + "…"
    profit = (n or {}).get("profit", p.get("value", 0))
    title = f"{'🔥' if p['score'] >= 4 else '💡'} ${profit:.2f} | {KIND_SHORT.get(p.get("mode"), str(p.get("mode") or "OPP"))} | {p['category']}"
    actions = [{"action": "view", "label": "فتح الطلب", "url": w["url"]}]
    if p.get("offer"):
        actions.append({"action": "view", "label": "فتح العرض", "url": p["offer"]["url"]})
    return title, msg, priority(p.get("score", opp.get("score", 0.0))), w["url"], actions


def send(title, message, prio=3, click=None, actions=None, tags=None):
    if not NTFY_TOPIC:
        print("[NTFY_TOPIC غير مضبوط]", title)
        return False
    try:
        prio_int = min(5, max(1, int(prio)))
    except Exception:
        prio_int = 3
    body = {"topic": NTFY_TOPIC, "title": str(title or "")[:200], "message": str(message or "")[:3900], "priority": prio_int}
    click_str = str(click or "").strip()
    if click_str.startswith(("http://", "https://")) and not any(ch.isspace() for ch in click_str):
        body["click"] = click_str
    if isinstance(actions, list):
        valid_actions = []
        for a in actions[:3]:
            if isinstance(a, dict) and a.get("label") and str(a.get("url", "")).strip().startswith(("http://", "https://")):
                valid_actions.append(a)
        if valid_actions:
            body["actions"] = valid_actions
    if tags:
        body["tags"] = tags
    req = urllib.request.Request(NTFY_SERVER.rstrip("/") + "/", data=json.dumps(body).encode("utf-8"),
                                 headers={"Content-Type": "application/json"}, method="POST")
    try:
        urllib.request.urlopen(req, timeout=20).read()
        return True
    except urllib.error.HTTPError as e:
        detail = ""
        try:
            detail = e.read().decode("utf-8", "replace").strip()
        except Exception:
            pass
        print("ntfy HTTP", e.code, detail)
        if e.code == 429:
            time.sleep(10)
    except Exception as ex:
        print("ntfy error", type(ex).__name__)
    return False


def notify(opp):
    if isinstance(opp, dict):
        opp = dict(opp)
        if opp.get("score") is None:
            opp["score"] = 0.0
        if opp.get("profit") is None:
            opp["profit"] = 0.0
    if not isinstance(opp.get("payload"), dict):
        opp = dict(opp)
        opp["payload"] = {
            "mode": opp.get("kind") or "diy",
            "category": "other",
            "community": "hunter_v2",
            "wanted": {"title": opp.get("token") or "فرصة مكتشفة", "url": "", "age_min": 5},
            "diy": {"budget": float(opp.get("profit") or 0.0), "cost": 0.0, "fees": 0.0, "profit": float(opp.get("profit") or 0.0), "margin": 0.0},
            "review": {"ai": False, "provider": "fallback", "verdict": "act", "confidence": 70, "risk": "low"},
        }
    kind = opp["payload"]["mode"]
    if db.notif_count_today() >= NTFY_DAILY_CAP:
        return False
    if kind == "free" and db.notif_count_today("free") >= FREE_MAX_PER_DAY:
        return False
    t, m, pr, click, acts = build(opp)
    ok = send(t, m, pr, click, acts)
    if ok:
        db.log_notif(kind)
        db.set_notified(opp.get("id", 0))
        time.sleep(1)
    return ok


if __name__ == "__main__":
    if sys.argv[1:] == ["--test"]:
        print("تم" if send("✅ AI Demand Hunter", "نجح الاختبار: التنبيهات تعمل على هاتفك.", 3) else "فشل الإرسال")

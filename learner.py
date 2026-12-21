import db
from collections import defaultdict


def learn():
    """يعدّل أوزان المجالات والمجتمعات بحدود [0.3, 2.0] اعتمادًا على علاماتك (good/bad/won) فقط."""
    st = defaultdict(lambda: [0, 0])
    for decision, pay in db.decisions_joined():
        if decision not in ("good", "won", "bad"):
            continue
        good = decision in ("good", "won")
        for key in ("cat:" + pay.get("category", "other"), "src:" + (pay.get("community") or "").lower()):
            st[key][0 if good else 1] += 1
    for key, (g, b) in st.items():
        if g + b >= 3:
            db.set_weight(key, round(min(2.0, max(0.3, 0.5 + 1.5 * g / (g + b))), 2))

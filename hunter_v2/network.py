"""Opportunity Network: link opportunities sharing real skills/resources."""
import re

TAGS = ("python", "excel", "pdf", "sheets", "automation", "design", "wordpress", "security", "data")

def related_pairs(items):
    edges = []
    for i, a in enumerate(items):
        a_terms = {t for t in TAGS if re.search(r"\b" + t + r"\b", (a.get("title", "") + " " + a.get("body", "")).lower())}
        if not a_terms:
            continue
        for b in items[i + 1:]:
            b_terms = {t for t in TAGS if re.search(r"\b" + t + r"\b", (b.get("title", "") + " " + b.get("body", "")).lower())}
            common = sorted(a_terms.intersection(b_terms))
            if common:
                edges.append((a["uid"], b["uid"], common))
    return edges
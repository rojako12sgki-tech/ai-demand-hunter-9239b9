"""Self-Learning Engine: learn from user approvals/rejections."""
from collections import Counter

def summarize_feedback(items):
    approved = [x for x in items if x.get("decision") == "approved_for_review"]
    rejected = [x for x in items if x.get("decision") == "rejected"]
    by_source = Counter(x.get("source") for x in approved)
    return {
        "approved_count": len(approved),
        "rejected_count": len(rejected),
        "top_approved_sources": dict(by_source.most_common(5)),
    }
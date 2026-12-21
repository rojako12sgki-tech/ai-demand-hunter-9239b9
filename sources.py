import gzip
import html
import json
import os
import random
import re
import time
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from config import BASE, OTHER_FEED_SECONDS, POLL_SECONDS, USER_AGENT
import db

_val = {}
_last_req_ts = 0.0


class Source:
    def __init__(self, name, kind, cat, every, url="", subs=None):
        self.name = name
        self.kind = kind
        self.cat = cat
        self.every = every
        self.url = url
        self.subs = subs or []
        self.next_due = random.uniform(0, min(every, 30))
        self.fails = 0
        self.disabled = False


def clean(t):
    t = html.unescape(re.sub(r"<[^>]+>", " ", t or ""))
    return re.sub(r"\s+", " ", t).strip()


def to_ts(v):
    if not v:
        return None
    try:
        d = parsedate_to_datetime(v)
    except Exception:
        try:
            d = datetime.fromisoformat(str(v).strip().replace("Z", "+00:00"))
        except Exception:
            return None
    if d.tzinfo is None:
        d = d.replace(tzinfo=timezone.utc)
    return d.timestamp()


def http_get(url, timeout=15):
    global _last_req_ts
    wait = (_last_req_ts + random.uniform(0.8, 1.8)) - time.time()
    if wait > 0:
        time.sleep(wait)
    _last_req_ts = time.time()

    headers = {
        "User-Agent": USER_AGENT or "ai-demand-hunter/1.0",
        "Accept-Encoding": "gzip",
        "Accept": "application/atom+xml, application/rss+xml, application/xml, text/xml;q=0.9, */*;q=0.1",
    }
    if url in _val:
        headers.update(_val[url])

    req = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            data = r.read()
            if r.headers.get("Content-Encoding") == "gzip":
                data = gzip.decompress(data)
            cond = {}
            if r.headers.get("ETag"):
                cond["If-None-Match"] = r.headers["ETag"]
            if r.headers.get("Last-Modified"):
                cond["If-Modified-Since"] = r.headers["Last-Modified"]
            if cond:
                _val[url] = cond
            return data
    except urllib.error.HTTPError as e:
        if e.code == 304:
            return None
        raise


def parse_feed(data):
    if not data:
        return []
    head = data.lstrip()[:160].lower()
    if head.startswith(b"<!doctype html") or head.startswith(b"<html"):
        raise ValueError("HTML instead of RSS/Atom")

    text = data.decode("utf-8", errors="replace")
    text = re.sub(r"[\x00-\x08\x0B\x0C\x0E-\x1F]", "", text).replace("&nbsp;", "&#160;")
    root = ET.fromstring(text.encode("utf-8"))

    items = []
    for e in root.iter():
        if e.tag.split("}")[-1] not in ("item", "entry"):
            continue
        d = {"uid": "", "title": "", "url": "", "body": "", "date": None, "updated": None, "community": "", "author": ""}
        for c in e:
            n = c.tag.split("}")[-1]
            if n == "title":
                d["title"] = clean(c.text)
            elif n in ("id", "guid"):
                d["uid"] = (c.text or "").strip()
            elif n == "link":
                href = c.get("href")
                if href and c.get("rel") in (None, "alternate") and not d["url"]:
                    d["url"] = href
                elif c.text and not d["url"]:
                    d["url"] = c.text.strip()
            elif n in ("content", "summary", "description") and not d["body"]:
                d["body"] = clean(c.text)
            elif n in ("published", "pubDate", "date"):
                d["date"] = d["date"] or c.text
            elif n == "updated":
                d["updated"] = c.text
            elif n == "category" and not d["community"]:
                t = c.get("label") or c.get("term") or c.text
                if t:
                    d["community"] = t.strip()
            elif n == "author":
                nm = c.find("{*}name")
                d["author"] = ((nm.text or "") if nm is not None else clean(c.text)).strip().replace("/u/", "")
        items.append({
            "uid": d["uid"] or d["url"],
            "title": d["title"],
            "url": d["url"],
            "body": d["body"][:1500],
            "ts": to_ts(d["date"] or d["updated"]),
            "community": d["community"],
            "author": d["author"],
        })
    return items


def fetch_source(src):
    if src.kind != "feed" or not src.url:
        return [], []
    data = http_get(src.url)
    items = parse_feed(data) if data else []
    for it in items:
        it["source"] = src.name
        it["community"] = it["community"] or src.name
        it["cat"] = src.cat
    return items, []


def load():
    path = os.path.join(BASE, "sources.json")
    with open(path, encoding="utf-8") as fh:
        cfg = json.load(fh)
    _ = db.dead_subs()
    out = []
    for f in cfg.get("feeds", []):
        out.append(
            Source(
                name=f["name"],
                kind="feed",
                cat=f.get("cat", "other"),
                every=int(f.get("every", OTHER_FEED_SECONDS)),
                url=f["url"],
            )
        )
    return out


def count_total(cfg_path=None):
    with open(cfg_path or os.path.join(BASE, "sources.json"), encoding="utf-8") as fh:
        cfg = json.load(fh)
    return len(cfg.get("feeds", []))

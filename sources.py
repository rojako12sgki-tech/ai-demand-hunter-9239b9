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
_sub_cat_map = {}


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


def _wait_rate_limit(min_s=5.0, max_s=9.0):
    global _last_req_ts
    wait = (_last_req_ts + random.uniform(min_s, max_s)) - time.time()
    if wait > 0:
        time.sleep(wait)
    _last_req_ts = time.time()


def http_get(url, timeout=25, retries=2):
    headers = {
        "User-Agent": USER_AGENT,
        "Accept-Encoding": "gzip",
        "Accept": "application/atom+xml, application/rss+xml, application/xml, text/xml, */*",
    }
    if url in _val:
        headers.update(_val[url])

    for attempt in range(retries + 1):
        _wait_rate_limit()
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
            if e.code == 429 and attempt < retries:
                retry_after = e.headers.get("Retry-After")
                if retry_after and retry_after.isdigit():
                    sleep_s = min(int(retry_after), 60)
                else:
                    sleep_s = 15 * (attempt + 1) + random.uniform(2, 6)
                time.sleep(sleep_s)
                continue
            raise
    return None


def parse_feed(data):
    root = ET.fromstring(data)
    items = []
    for e in root.iter():
        if e.tag.split("}")[-1] not in ("item", "entry"):
            continue
        d = {
            "uid": "",
            "title": "",
            "url": "",
            "body": "",
            "date": None,
            "updated": None,
            "community": "",
            "author": "",
        }
        for c in e:
            n = c.tag.split("}")[-1]
            if n == "title":
                d["title"] = clean(c.text)
            elif n in ("id", "guid"):
                d["uid"] = (c.text or "").strip()
            elif n == "link":
                href = c.get("href")
                if href:
                    if c.get("rel") in (None, "alternate") and not d["url"]:
                        d["url"] = href
                elif c.text and not d["url"]:
                    d["url"] = c.text.strip()
            elif n in ("content", "summary", "description"):
                if not d["body"]:
                    d["body"] = clean(c.text)
            elif n in ("published", "pubDate", "date"):
                d["date"] = d["date"] or c.text
            elif n == "updated":
                d["updated"] = c.text
            elif n == "category":
                t = c.get("label") or c.get("term") or c.text
                if t and not d["community"]:
                    d["community"] = t.strip()
            elif n == "author":
                nm = c.find("{*}name")
                d["author"] = (
                    (nm.text or "") if nm is not None else clean(c.text)
                ).strip().replace("/u/", "")

        body = re.sub(r"submitted by.*$", "", d["body"], flags=re.I)[:1500]
        items.append({
            "uid": d["uid"] or d["url"],
            "title": d["title"],
            "url": d["url"],
            "body": body.strip(),
            "ts": to_ts(d["date"] or d["updated"]),
            "community": d["community"],
            "author": d["author"],
        })
    return items


def fetch_reddit(subs, limit=50):
    url = f"https://old.reddit.com/r/{'+'.join(subs)}/new/.rss?limit={limit}"
    try:
        data = http_get(url)
    except urllib.error.HTTPError as e:
        if e.code == 404:
            if len(subs) == 1:
                return [], list(subs)
            mid = len(subs) // 2
            a, da = fetch_reddit(subs[:mid], limit=limit)
            b, db_dead = fetch_reddit(subs[mid:], limit=limit)
            return a + b, da + db_dead
        raise
    return (parse_feed(data) if data else []), []


def fetch_source(src):
    if src.kind == "reddit":
        items, dead = fetch_reddit(src.subs)
        for it in items:
            comm = (it.get("community") or "").strip()
            comm_key = comm.lower().replace("r/", "").strip("/")
            it["community"] = comm or "reddit"
            it["cat"] = _sub_cat_map.get(comm_key, src.cat)
            it["source"] = src.name
        return items, dead

    data = http_get(src.url)
    items = parse_feed(data) if data else []
    for it in items:
        it["source"] = src.name
        it["community"] = it["community"] or src.name
        it["cat"] = src.cat
    return items, []


def load(batch_size=30):
    global _sub_cat_map
    path = os.path.join(BASE, "sources.json")
    with open(path, encoding="utf-8") as fh:
        cfg = json.load(fh)

    dead = db.dead_subs()
    _sub_cat_map = {}
    all_subs = []
    seen = set()

    for g in cfg.get("reddit", []):
        cat = g.get("cat", "other")
        for s in g.get("subs", []):
            key = s.strip().lower()
            if not key or key in dead or key in seen:
                continue
            seen.add(key)
            _sub_cat_map[key] = cat
            all_subs.append(s.strip())

    out = []
    for i in range(0, len(all_subs), batch_size):
        chunk = all_subs[i:i + batch_size]
        out.append(
            Source(
                name=f"reddit:batch:{i // batch_size + 1}",
                kind="reddit",
                cat="mixed",
                every=POLL_SECONDS,
                subs=chunk,
            )
        )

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
    return sum(len(g["subs"]) for g in cfg.get("reddit", [])) + len(cfg.get("feeds", []))

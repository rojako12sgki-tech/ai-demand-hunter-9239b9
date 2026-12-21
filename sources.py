import gzip, html, json, os, re, time, random
import urllib.request, urllib.error
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from config import BASE, USER_AGENT, POLL_SECONDS, OTHER_FEED_SECONDS
import db

_val = {}


class Source:
    def __init__(self, name, kind, cat, every, url="", subs=None):
        self.name, self.kind, self.cat, self.every = name, kind, cat, every
        self.url, self.subs = url, subs or []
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


def http_get(url, timeout=25):
    h = {"User-Agent": USER_AGENT, "Accept-Encoding": "gzip",
         "Accept": "application/atom+xml, application/rss+xml, application/xml, text/xml, */*"}
    if url in _val:
        h.update(_val[url])
    req = urllib.request.Request(url, headers=h)
    try:
        r = urllib.request.urlopen(req, timeout=timeout)
    except urllib.error.HTTPError as e:
        if e.code == 304:
            return None
        raise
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


def parse_feed(data):
    root = ET.fromstring(data)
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
                d["author"] = ((nm.text or "") if nm is not None else clean(c.text)).strip().replace("/u/", "")
        body = re.sub(r"submitted by.*$", "", d["body"], flags=re.I)[:1500]
        items.append({"uid": d["uid"] or d["url"], "title": d["title"], "url": d["url"], "body": body.strip(),
                      "ts": to_ts(d["date"] or d["updated"]), "community": d["community"], "author": d["author"]})
    return items


def fetch_reddit(subs):
    url = "https://www.reddit.com/r/" + "+".join(subs) + "/new/.rss?limit=100"
    try:
        data = http_get(url)
    except urllib.error.HTTPError as e:
        if e.code == 404:
            if len(subs) == 1:
                return [], list(subs)
            mid = len(subs) // 2
            a, da = fetch_reddit(subs[:mid])
            b, dbb = fetch_reddit(subs[mid:])
            return a + b, da + dbb
        raise
    return (parse_feed(data) if data else []), []


def fetch_source(src):
    if src.kind == "reddit":
        items, dead = fetch_reddit(src.subs)
        for it in items:
            it["source"] = src.name
            it["community"] = it["community"] or "reddit"
        return items, dead
    data = http_get(src.url)
    items = parse_feed(data) if data else []
    for it in items:
        it["source"] = src.name
        it["community"] = it["community"] or src.name
    return items, []


def load():
    path = os.path.join(BASE, "sources.json")
    cfg = json.load(open(path, encoding="utf-8"))
    dead = db.dead_subs()
    out = []
    for g in cfg.get("reddit", []):
        subs = [s for s in g["subs"] if s.lower() not in dead]
        for i in range(0, len(subs), 10):
            chunk = subs[i:i + 10]
            out.append(Source(f"reddit:{g['cat']}:{i // 10 + 1}", "reddit", g["cat"], POLL_SECONDS, subs=chunk))
    for f in cfg.get("feeds", []):
        out.append(Source(f["name"], "feed", f.get("cat", "other"), int(f.get("every", OTHER_FEED_SECONDS)), url=f["url"]))
    return out


def count_total(cfg_path=None):
    cfg = json.load(open(cfg_path or os.path.join(BASE, "sources.json"), encoding="utf-8"))
    return sum(len(g["subs"]) for g in cfg.get("reddit", [])) + len(cfg.get("feeds", []))

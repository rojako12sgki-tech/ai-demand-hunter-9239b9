"""Fetch legal public RSS/Atom/JSON sources safely with per-source adapters."""
import html
import json
import logging
import re
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from .settings import SOURCES, USER_AGENT

log = logging.getLogger(__name__)
ATOM = "{http://www.w3.org/2005/Atom}"

def clean(text):
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]*>", " ", text or ""))).strip()

def parse_feed(data, source):
    root = ET.fromstring(data)
    out = []
    if root.tag == "rss":
        for e in root.findall("./channel/item"):
            url = (e.findtext("link") or "").strip()
            uid = (e.findtext("guid") or url).strip()
            out.append({
                "uid": uid, "source": source,
                "title": clean(e.findtext("title")),
                "body": clean(e.findtext("description"))[:3000],
                "url": url,
            })
    elif root.tag == ATOM + "feed":
        for e in root.findall(ATOM + "entry"):
            link = e.find(ATOM + "link")
            url = (link.get("href", "") if link is not None else "").strip()
            uid = (e.findtext(ATOM + "id") or url).strip()
            out.append({
                "uid": uid, "source": source,
                "title": clean(e.findtext(ATOM + "title")),
                "body": clean(e.findtext(ATOM + "content") or e.findtext(ATOM + "summary"))[:3000],
                "url": url,
            })
    else:
        raise ValueError("Unsupported feed type")
    return [x for x in out if x["uid"] and x["url"].startswith("https://")]

def parse_arbeitnow(data, source):
    payload = json.loads(data.decode("utf-8", errors="replace"))
    out = []
    for row in payload.get("data", []):
        url = (row.get("url") or "").strip()
        uid = (row.get("slug") or url).strip()
        if not uid or not url.startswith("https://"):
            continue
        remote_flag = "worldwide remote " if row.get("remote") else ""
        body = f"{remote_flag}Location: {row.get('location','')} Tags: {','.join(row.get('tags',[]))} {clean(row.get('description',''))}"[:3000]
        out.append({"uid": f"arbeitnow:{uid}", "source": source, "title": clean(row.get("title")), "body": body, "url": url})
    return out

def parse_remoteok(data, source):
    payload = json.loads(data.decode("utf-8", errors="replace"))
    rows = payload if isinstance(payload, list) else payload.get("jobs", [])
    out = []
    for row in rows:
        if not isinstance(row, dict) or not row.get("position"):
            continue
        url = (row.get("url") or "").strip()
        uid = str(row.get("id") or row.get("slug") or url).strip()
        if not uid or not url.startswith("https://"):
            continue
        loc = row.get("location") or "remote"
        tags = ",".join(row.get("tags", []) if isinstance(row.get("tags"), list) else [])
        body = f"Location: {loc} Tags: {tags} {clean(row.get('description',''))}"[:3000]
        out.append({"uid": f"remoteok:{uid}", "source": source, "title": clean(row.get("position")), "body": body, "url": url})
    return out

def parse_remotive(data, source):
    payload = json.loads(data.decode("utf-8", errors="replace"))
    out = []
    for row in payload.get("jobs", []):
        url = (row.get("url") or "").strip()
        uid = str(row.get("id") or url).strip()
        if not uid or not url.startswith("https://"):
            continue
        loc = row.get("candidate_required_location") or "remote"
        body = f"Location: {loc} Category: {row.get('category','')} {clean(row.get('description',''))}"[:3000]
        out.append({"uid": f"remotive:{uid}", "source": source, "title": clean(row.get("title")), "body": body, "url": url})
    return out

def parse_himalayas(data, source):
    payload = json.loads(data.decode("utf-8", errors="replace"))
    rows = payload.get("jobs") or payload.get("data") or []
    out = []
    for row in rows:
        url = (row.get("applicationLink") or row.get("url") or "").strip()
        uid = str(row.get("guid") or row.get("id") or url).strip()
        if not uid or not url.startswith("https://"):
            continue
        countries = ",".join(row.get("locationRestrictions", []) if isinstance(row.get("locationRestrictions"), list) else [])
        body = f"Location: {countries or 'worldwide'} {clean(row.get('description',''))}"[:3000]
        out.append({"uid": f"himalayas:{uid}", "source": source, "title": clean(row.get("title")), "body": body, "url": url})
    return out

PARSERS = {
    "rss": parse_feed,
    "json_arbeitnow": parse_arbeitnow,
    "json_remoteok": parse_remoteok,
    "json_remotive": parse_remotive,
    "json_himalayas": parse_himalayas,
}

def fetch(sources=None):
    items, stats, seen = [], {}, set()
    for src in (SOURCES if sources is None else sources):
        name, url, kind = src["name"], src["url"], src.get("kind", "rss")
        if urllib.parse.urlsplit(url).scheme != "https":
            stats[name] = {"ok": False, "count": 0, "error": "non_https"}
            continue
        parser = PARSERS.get(kind)
        if not parser:
            stats[name] = {"ok": False, "count": 0, "error": f"unsupported_kind:{kind}"}
            continue
        try:
            req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/json, application/xml, text/xml, */*"})
            with urllib.request.urlopen(req, timeout=20) as resp:
                data = resp.read(5_000_001)
            if len(data) > 5_000_000:
                stats[name] = {"ok": False, "count": 0, "error": "too_large"}
                continue
            parsed = parser(data, name)
            added = 0
            for it in parsed:
                if it["uid"] not in seen:
                    seen.add(it["uid"])
                    items.append(it)
                    added += 1
            stats[name] = {"ok": True, "count": added, "error": None}
            log.info("%s: %d items", name, added)
        except (urllib.error.URLError, TimeoutError, ValueError, ET.ParseError, json.JSONDecodeError) as exc:
            stats[name] = {"ok": False, "count": 0, "error": str(exc)[:200]}
            log.warning("Source %s unavailable: %s", name, exc)
    return items, stats
import argparse
import concurrent.futures
import gzip
import json
import os
import re
import sys
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET

DEFAULT_UA = "Mozilla/5.0 (compatible; ai-demand-hunter-validator/1.0)"
ENTRY_TAGS = {"item", "entry"}


def load_candidates(path: str):
    ext = os.path.splitext(path)[1].lower()
    entries = []
    seen = set()

    if ext in (".opml", ".xml"):
        tree = ET.parse(path)
        root = tree.getroot()
        for outline in root.iter("outline"):
            url = (outline.attrib.get("xmlUrl") or outline.attrib.get("url") or "").strip()
            if not url or url in seen:
                continue
            seen.add(url)
            title = (outline.attrib.get("text") or outline.attrib.get("title") or "").strip()
            cat = (outline.attrib.get("category") or "other").strip()
            entries.append({"name": title, "cat": cat, "url": url})
        return entries

    with open(path, encoding="utf-8-sig") as fh:
        for line in fh:
            raw = line.strip()
            if not raw or raw.startswith("#"):
                continue
            # صيغة اختيارية: cat|name|url أو url فقط
            parts = [p.strip() for p in raw.split("|")]
            if len(parts) >= 3:
                cat, name, url = parts[0], parts[1], parts[2]
            elif len(parts) == 2:
                cat, name, url = "other", parts[0], parts[1]
            else:
                cat, name, url = "other", "", parts[0]

            if url in seen:
                continue
            seen.add(url)
            entries.append({"name": name, "cat": cat or "other", "url": url})

    return entries


def slug_name(url: str, fallback: str, index: int) -> str:
    if fallback:
        base = re.sub(r"[^a-zA-Z0-9_-]+", "_", fallback.lower()).strip("_")
        if base:
            return base[:40]
    host = re.sub(r"^https?://(www\.)?", "", url).split("/")[0]
    host = re.sub(r"[^a-zA-Z0-9_-]+", "_", host.lower()).strip("_") or "feed"
    return f"{host}_{index}"


def looks_like_html_challenge(text: str) -> bool:
    head = text.lstrip()[:400].lower()
    if head.startswith("<!doctype html") or head.startswith("<html"):
        return True
    markers = (
        "cloudflare",
        "checking your browser",
        "enable javascript",
        "access denied",
        "403 forbidden",
        "/login",
        "captcha",
    )
    return any(m in head for m in markers)


def validate_one(entry: dict, index: int, timeout: int, min_items: int):
    url = entry["url"]
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": DEFAULT_UA,
            "Accept": "application/atom+xml, application/rss+xml, application/xml, text/xml;q=0.9, */*;q=0.1",
            "Accept-Encoding": "gzip",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            status = getattr(resp, "status", 200)
            final_url = resp.geturl() or url
            ctype = (resp.headers.get("Content-Type") or "").lower()
            raw = resp.read(2_000_000)
            if resp.headers.get("Content-Encoding") == "gzip":
                raw = gzip.decompress(raw)
    except urllib.error.HTTPError as e:
        return "fail", {"url": url, "reason": f"HTTP {e.code}"}
    except Exception as e:
        return "fail", {"url": url, "reason": f"{type(e).__name__}: {e}"}

    if "/login" in final_url.lower():
        return "fail", {"url": url, "reason": f"Redirected to login ({final_url})"}

    text = raw.decode("utf-8", errors="replace")
    if looks_like_html_challenge(text):
        return "fail", {"url": url, "reason": f"HTML/challenge response (status={status}, ctype={ctype})"}

    cleaned = re.sub(r"[\x00-\x08\x0B\x0C\x0E-\x1F]", "", text).replace("&nbsp;", "&#160;")
    try:
        root = ET.fromstring(cleaned.encode("utf-8"))
    except ET.ParseError as e:
        return "fail", {"url": url, "reason": f"XML ParseError: {e}"}

    count = sum(1 for el in root.iter() if el.tag.split("}")[-1] in ENTRY_TAGS)
    if count < min_items:
        return "fail", {"url": url, "reason": f"Too few items ({count} < {min_items})"}

    feed_obj = {
        "name": slug_name(url, entry["name"], index),
        "cat": entry["cat"],
        "every": 3600,
        "url": url,
    }
    return "ok", {"feed": feed_obj, "items": count, "status": status}


def main():
    parser = argparse.ArgumentParser(description="Validate RSS/Atom feeds and build sources.json")
    parser.add_argument("--input", required=True, help="Path to .txt or .opml candidate feeds file")
    parser.add_argument("--out", default="sources.json", help="Output sources.json path")
    parser.add_argument("--quarantine", default="quarantine.json", help="Rejected feeds report path")
    parser.add_argument("--workers", type=int, default=12, help="Concurrent worker threads")
    parser.add_argument("--timeout", type=int, default=12, help="Per-request timeout in seconds")
    parser.add_argument("--min-items", type=int, default=1, help="Minimum item/entry elements required")
    parser.add_argument("--keep-reddit", action="store_true", help="Preserve existing reddit array in sources.json")
    parser.add_argument("--allow-empty", action="store_true", help="Allow overwriting sources.json even when 0 feeds are valid")
    args = parser.parse_args()

    candidates = load_candidates(args.input)
    if not candidates:
        print("No candidate feeds found.", file=sys.stderr)
        sys.exit(1)

    existing_reddit = []
    if args.keep_reddit and os.path.exists(args.out):
        with open(args.out, encoding="utf-8") as fh:
            existing_reddit = json.load(fh).get("reddit", [])

    valid_feeds = []
    quarantined = []

    with concurrent.futures.ThreadPoolExecutor(max_workers=args.workers) as pool:
        futures = {
            pool.submit(validate_one, entry, idx + 1, args.timeout, args.min_items): entry
            for idx, entry in enumerate(candidates)
        }
        for fut in concurrent.futures.as_completed(futures):
            status, info = fut.result()
            if status == "ok":
                valid_feeds.append(info["feed"])
            else:
                quarantined.append(info)

    valid_feeds.sort(key=lambda x: x["name"])

    if not valid_feeds and not args.allow_empty:
        print("Aborting: 0 valid feeds (network/DNS issue). Use --allow-empty to force.", file=sys.stderr)
        sys.exit(2)

    out_payload = {
        "reddit": existing_reddit,
        "feeds": valid_feeds,
    }
    with open(args.out, "w", encoding="utf-8") as fh:
        json.dump(out_payload, fh, ensure_ascii=False, indent=2)

    with open(args.quarantine, "w", encoding="utf-8") as fh:
        json.dump(quarantined, fh, ensure_ascii=False, indent=2)

    print(f"Checked: {len(candidates)} | Valid: {len(valid_feeds)} | Quarantined: {len(quarantined)}")
    print(f"Saved: {args.out} and {args.quarantine}")


if __name__ == "__main__":
    main()

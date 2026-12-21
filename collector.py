import hashlib
import importlib
import sys
import types
from pathlib import Path
from typing import Any, Dict, Iterable, Iterator, List

ROOT = Path(__file__).resolve().parent
V2 = ROOT / "hunter_v2"
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

if "hunter_v2" not in sys.modules:
    pkg = types.ModuleType("hunter_v2")
    pkg.__path__ = [str(V2)]
    sys.modules["hunter_v2"] = pkg

try:
    _v2_collector = importlib.import_module("hunter_v2.collector")
except ImportError:
    if str(V2) not in sys.path:
        sys.path.insert(0, str(V2))
    import settings as _v2_settings
    sys.modules.setdefault("hunter_v2.settings", _v2_settings)
    _v2_collector = importlib.import_module("hunter_v2.collector")

def _normalize_item(item: Any) -> Dict[str, Any]:
    if isinstance(item, dict):
        rec = dict(item)
    else:
        rec = {"title": str(item), "body": "", "url": "", "community": "hunter_v2"}
    title = str(rec.get("title") or rec.get("subject") or "").strip()
    url = str(rec.get("url") or rec.get("link") or "").strip()
    body = str(rec.get("body") or rec.get("summary") or rec.get("description") or "").strip()
    community = str(rec.get("community") or rec.get("source") or rec.get("feed") or "hunter_v2").strip()
    uid = str(rec.get("uid") or rec.get("id") or "").strip()
    if not uid:
        seed = f"{community}|{url}|{title}".encode("utf-8", errors="ignore")
        uid = hashlib.sha256(seed).hexdigest()[:24]
    rec["uid"] = uid
    rec["title"] = title
    rec["url"] = url
    rec["body"] = body
    rec["community"] = community
    return rec

def _flatten(obj: Any) -> Iterator[Dict[str, Any]]:
    if obj is None:
        return
    if isinstance(obj, dict):
        yield _normalize_item(obj)
        return
    if isinstance(obj, (list, tuple, set)):
        for sub in obj:
            yield from _flatten(sub)
        return
    if isinstance(obj, Iterable) and not isinstance(obj, (str, bytes)):
        for sub in obj:
            yield from _flatten(sub)
        return
    yield _normalize_item(obj)

def fetch(*args, **kwargs) -> Iterator[Dict[str, Any]]:
    raw = _v2_collector.fetch(*args, **kwargs)
    yield from _flatten(raw)

def __getattr__(name: str):
    return getattr(_v2_collector, name)

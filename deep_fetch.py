import httpx
from bs4 import BeautifulSoup

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/124.0 Safari/537.36",
    "Accept-Language": "en-US,en;q=0.9,ar;q=0.8",
}

def fetch_page_excerpt(url: str, max_chars: int = 1800) -> str:
    if not url or not url.startswith(("http://", "https://")):
        return ""
    try:
        with httpx.Client(timeout=12.0, follow_redirects=True, headers=HEADERS) as client:
            r = client.get(url)
            r.raise_for_status()
            soup = BeautifulSoup(r.text, "html.parser")
            for tag in soup(["script", "style", "noscript", "nav", "footer"]):
                tag.decompose()
            text = " ".join(soup.get_text(" ", strip=True).split())
            return text[:max_chars]
    except Exception:
        return ""

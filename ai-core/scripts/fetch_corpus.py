"""Fetch a small, reproducible Wikipedia corpus (CC BY-SA 4.0).

Each article is saved as JSON with its revision id and URL, so the eval set
can always be traced back to the exact text it was written against.

Usage: python scripts/fetch_corpus.py
"""

from __future__ import annotations

import json
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

OUT_DIR = Path(__file__).resolve().parent.parent / "data" / "corpus"
USER_AGENT = "startuplens-ai-corpus/0.1 (educational project)"

ARTICLES: list[tuple[str, str]] = [
    ("vi", "Công nghệ tài chính"),
    ("vi", "Ví điện tử"),
    ("vi", "Khởi nghiệp"),
    ("vi", "Ngân hàng Nhà nước Việt Nam"),
    ("vi", "Thanh toán di động"),
    ("vi", "Gọi vốn cộng đồng"),
    ("vi", "Kỳ lân (tài chính)"),
    ("vi", "Thương mại điện tử"),
    ("vi", "Tiền điện tử"),
    ("vi", "Phần mềm dạng dịch vụ"),
    ("en", "Venture capital"),
    ("en", "Customer acquisition cost"),
    ("en", "Churn rate"),
    ("en", "Product-market fit"),
    ("en", "Network effect"),
    ("en", "Economic moat"),
    ("en", "Software as a service"),
    ("en", "Series A round"),
    ("en", "Switching barriers"),
    ("en", "Financial technology"),
    ("en", "Due diligence"),
]


def fetch_article(lang: str, title: str, attempts: int = 5) -> dict | None:
    params = urllib.parse.urlencode(
        {
            "action": "query",
            "prop": "extracts|info",
            "inprop": "url",
            "explaintext": "1",
            "redirects": "1",
            "format": "json",
            "formatversion": "2",
            "titles": title,
        }
    )
    url = f"https://{lang}.wikipedia.org/w/api.php?{params}"
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})

    for attempt in range(attempts):
        try:
            with urllib.request.urlopen(request, timeout=20) as response:
                payload = json.loads(response.read().decode("utf-8"))
            page = payload["query"]["pages"][0]
            if page.get("missing"):
                return None
            return {
                "id": f"{lang}:{page['title']}",
                "lang": lang,
                "title": page["title"],
                "url": page["fullurl"],
                "revid": page["lastrevid"],
                "license": "CC BY-SA 4.0",
                "text": page["extract"],
            }
        except (OSError, ValueError, KeyError) as error:
            wait = 15 * 2**attempt
            print(f"  retry {attempt + 1} for {title!r} in {wait}s: {error}")
            time.sleep(wait)
    raise RuntimeError(f"Failed to fetch {lang}:{title}")


def safe_filename(doc_id: str) -> str:
    return "".join(c if c.isalnum() else "_" for c in doc_id) + ".json"


def main() -> int:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    for lang, title in ARTICLES:
        doc = fetch_article(lang, title)
        if doc is None:
            print(f"MISSING {lang}:{title}")
        elif len(doc["text"]) < 500:
            print(f"SKIP (too short) {doc['id']} {len(doc['text'])} chars")
        else:
            path = OUT_DIR / safe_filename(doc["id"])
            path.write_text(json.dumps(doc, ensure_ascii=False, indent=1), "utf-8")
            print(f"OK {doc['id']} rev={doc['revid']} {len(doc['text'])} chars")
        time.sleep(5)  # extracts are expensive; stay well under rate limits
    return 0


if __name__ == "__main__":
    sys.exit(main())

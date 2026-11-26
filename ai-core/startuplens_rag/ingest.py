"""Load the corpus and strip Wikipedia boilerplate sections."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path

from .text import normalize

# Sections that contain links/citations, not content worth retrieving.
BOILERPLATE_SECTIONS = {
    "references", "see also", "external links", "further reading", "notes",
    "bibliography", "sources", "citations",
    "tham khảo", "xem thêm", "liên kết ngoài", "chú thích", "đọc thêm",
    "ghi chú", "nguồn",
}

HEADING = re.compile(r"^(={2,6})\s*(.+?)\s*\1\s*$", re.MULTILINE)


@dataclass(frozen=True)
class Document:
    id: str
    lang: str
    title: str
    url: str
    revid: int
    text: str


def remove_boilerplate(text: str) -> str:
    """Drop a boilerplate section and everything nested under it."""
    kept: list[str] = []
    skip_level: int | None = None

    for line in text.split("\n"):
        match = HEADING.match(line)
        if match:
            level = len(match.group(1))
            name = match.group(2).strip().lower()
            if skip_level is not None and level <= skip_level:
                skip_level = None
            if skip_level is None and name in BOILERPLATE_SECTIONS:
                skip_level = level
        if skip_level is None:
            kept.append(line)

    return "\n".join(kept)


def load_corpus(corpus_dir: Path) -> list[Document]:
    docs = []
    for path in sorted(corpus_dir.glob("*.json")):
        raw = json.loads(path.read_text("utf-8"))
        docs.append(
            Document(
                id=raw["id"],
                lang=raw["lang"],
                title=raw["title"],
                url=raw["url"],
                revid=raw["revid"],
                text=normalize(remove_boilerplate(raw["text"])),
            )
        )
    if not docs:
        raise FileNotFoundError(f"No corpus files in {corpus_dir}")
    return docs

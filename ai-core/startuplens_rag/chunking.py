"""Two chunking strategies, compared in the ablation.

A. fixed_size_chunks: sliding window of N words with overlap.
   + simple, predictable size
   - cuts sentences/sections in half; overlap duplicates text in the index

B. section_chunks: split on headings, then pack whole paragraphs up to N words.
   + chunks follow the author's structure, carry a section title
   - uneven sizes; very long paragraphs still need a fixed-size fallback

Sizes are in words (whitespace tokens), not model tokens. For
multilingual-e5-small (max 512 tokens), 200 words stays under the limit for
both English and Vietnamese — scripts/show_tokenization.py measures this.
"""

from __future__ import annotations

from dataclasses import dataclass

from .ingest import HEADING, Document


@dataclass(frozen=True)
class Chunk:
    id: str
    doc_id: str
    title: str
    url: str
    section: str
    text: str

    @property
    def embed_text(self) -> str:
        """Text sent to the embedder: a short header gives the chunk context."""
        header = self.title if not self.section else f"{self.title} — {self.section}"
        return f"{header}\n{self.text}"


def _windows(words: list[str], size: int, overlap: int) -> list[list[str]]:
    if size <= 0 or not 0 <= overlap < size:
        raise ValueError("require size > 0 and 0 <= overlap < size")
    step = size - overlap
    out = []
    for start in range(0, len(words), step):
        out.append(words[start : start + size])
        if start + size >= len(words):
            break
    return out


def fixed_size_chunks(doc: Document, size: int = 200, overlap: int = 40) -> list[Chunk]:
    # Headings are removed so they don't count as content words.
    body = HEADING.sub(" ", doc.text)
    words = body.split()
    return [
        Chunk(f"{doc.id}#fixed-{i}", doc.id, doc.title, doc.url, "", " ".join(w))
        for i, w in enumerate(_windows(words, size, overlap))
    ]


def _split_sections(text: str) -> list[tuple[str, str]]:
    """Return (section_title, section_body) pairs; the lead has title ''."""
    sections: list[tuple[str, str]] = []
    current_title, current_lines = "", []
    for line in text.split("\n"):
        match = HEADING.match(line)
        if match:
            sections.append((current_title, "\n".join(current_lines)))
            current_title, current_lines = match.group(2).strip(), []
        else:
            current_lines.append(line)
    sections.append((current_title, "\n".join(current_lines)))
    return [(t, b.strip()) for t, b in sections if b.strip()]


def section_chunks(doc: Document, max_words: int = 200) -> list[Chunk]:
    chunks: list[Chunk] = []

    def emit(section: str, words: list[str]) -> None:
        chunk_id = f"{doc.id}#sec-{len(chunks)}"
        chunks.append(Chunk(chunk_id, doc.id, doc.title, doc.url, section, " ".join(words)))

    for section, body in _split_sections(doc.text):
        buffer: list[str] = []
        for paragraph in body.split("\n"):
            words = paragraph.split()
            if not words:
                continue
            if len(words) > max_words:
                # Fallback: a single huge paragraph gets a fixed window.
                if buffer:
                    emit(section, buffer)
                    buffer = []
                for window in _windows(words, max_words, max_words // 5):
                    emit(section, window)
            elif len(buffer) + len(words) > max_words:
                emit(section, buffer)
                buffer = list(words)
            else:
                buffer.extend(words)
        if buffer:
            emit(section, buffer)
    return chunks


STRATEGIES = {
    "fixed": fixed_size_chunks,
    "section": section_chunks,
}


def chunk_corpus(docs: list[Document], strategy: str) -> list[Chunk]:
    fn = STRATEGIES[strategy]
    return [chunk for doc in docs for chunk in fn(doc)]

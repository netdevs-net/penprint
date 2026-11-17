"""Turn page or API HTML into clean text lines, and remove site-wide boilerplate by frequency.

Lessons from the first test site: about 80% of the raw words on a page were the member wall,
footer and rotating widgets, so every measurement must run on text with those lines removed.
"""
import collections
import html
import re

STRUCTURAL = {"about this activity", "directions for caregivers:", "short description:", "supply list:", "method:", "fun fact:"}


def norm(line: str) -> str:
    return re.sub(r"\s+", " ", line.strip().lower())


def html_to_lines(raw: str) -> list:
    raw = re.sub(r"(?is)<(script|style|noscript|svg|iframe|form|button|figure)[^>]*>.*?</\1>", "", raw or "")
    raw = re.sub(r"(?i)</(p|div|li|h[1-6]|tr|br)>|<br\s*/?>", "\n", raw)
    text = html.unescape(re.sub(r"<[^>]+>", " ", raw))
    text = re.sub(r"[ \t\xa0]+", " ", text)
    return [l.strip() for l in text.split("\n") if l.strip()]


def find_boilerplate(docs: dict, keep: set = None, min_share: float = 0.05, min_docs: int = 6, long_words: int = 8, long_min_docs: int = 4) -> set:
    """Lines that repeat across many documents. `docs` maps id -> list of lines."""
    keep = (keep or set()) | STRUCTURAL
    counts = collections.Counter()
    for lines in docs.values():
        for k in {norm(l) for l in lines}:
            counts[k] += 1
    n = len(docs)
    need = max(min_docs, int(n * min_share))
    bad = set()
    for k, c in counts.items():
        if k in keep:
            continue
        if c >= need or (len(k.split()) >= long_words and c >= long_min_docs):
            bad.add(k)
    return bad


def clean_docs(docs: dict, bad: set) -> dict:
    return {i: [l for l in lines if norm(l) not in bad] for i, lines in docs.items()}


def word_count(lines: list) -> int:
    return len(" ".join(lines).split())

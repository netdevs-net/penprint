"""Propose rules by comparing the author's own text with text that is not hers.

A rule is only a proposal. The owner approves or rejects each one (see main.py). Evidence is
returned with every rule so the owner can see why it was proposed.
"""
import collections
import re

def _load_tells() -> list:
    """Phrases from packs/tells.json that the n-gram miner can see (one to three plain words).
    They are only ever proposed when the control text overuses them and the author's own text does not."""
    import json
    from pathlib import Path
    p = Path(__file__).resolve().parent.parent / "packs" / "tells.json"
    out = ["rather than", "meaningful", "sense of", "a sense of", "deceptively simple", "works beautifully", "tapestry", "delve", "in today's", "it's important to note", "journey", "gentle", "gently", "fosters", "beautifully", "deeply"]
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return out
    for ph in data.get("ai_tells", []):
        w = tokens(ph)
        if 1 <= len(w) <= 3 and re.fullmatch(r"[a-z’' ]+", ph.lower()):
            norm = " ".join(w)
            if norm not in out:
                out.append(norm)
    return out


KNOWN_TELLS = None  # filled after tokens() is defined


def tokens(text: str) -> list:
    return re.findall(r"[a-z’']+", text.lower().replace("’", "'"))


def ngram_counts(texts: list, sizes=(1, 2, 3)) -> collections.Counter:
    c = collections.Counter()
    for t in texts:
        w = tokens(t)
        for n in sizes:
            for i in range(len(w) - n + 1):
                c[" ".join(w[i:i + n])] += 1
    return c


KNOWN_TELLS = _load_tells()


def total_words(texts: list) -> int:
    return sum(len(tokens(t)) for t in texts) or 1


STOP = set("the a an and or of to in is it that this for on with as are be was you your they their them we our at by from can may if so not but".split())


def stylistic(phrase: str) -> bool:
    """Discovered phrases must be made mostly of function words, so topic phrases such as
    'problem solving' or 'older adults' (which differ between sets of posts for reasons of subject,
    not style) are never proposed. Known AI tells are always considered."""
    w = phrase.split()
    hits = sum(1 for x in w if x in STOP)
    return (len(w) == 2 and hits == 2) or (len(w) == 3 and hits >= 2)


def mine(hers: list, control: list, min_control: int = 8, ratio: float = 5.0, max_hers_rate: float = 2.0) -> list:
    """Return candidate rules. Rates are per 10,000 words."""
    h_words, c_words = total_words(hers), total_words(control)
    hc, cc = ngram_counts(hers), ngram_counts(control)
    out = []
    em_h = sum(t.count("—") for t in hers) * 1000 / h_words
    em_c = sum(t.count("—") for t in control) * 1000 / c_words
    if em_h < 0.5 and em_c >= 3 * max(em_h, 0.1):
        out.append({"phrase": "—", "kind": "em_dash", "setting": "EM_DASH: block", "hers_per_1000": round(em_h, 2), "control_per_1000": round(em_c, 2), "confidence": "high", "source": "statistic"})
    seen = set()
    known = [p for p in KNOWN_TELLS if p in cc]
    discovered = []
    for p, c in cc.items():
        if p in KNOWN_TELLS or c < max(min_control, 10) or not stylistic(p) or all(w in STOP for w in p.split()):
            continue
        if hc.get(p, 0) == 0 and (c * 10000 / c_words) >= 8 * 0.5:
            discovered.append((c, p))
    discovered = [p for _, p in sorted(discovered, reverse=True)[:5]]
    for p in known + discovered:
        if p in seen or all(w in STOP for w in p.split()):
            continue
        hr = hc.get(p, 0) * 10000 / h_words
        cr = cc.get(p, 0) * 10000 / c_words
        if cc.get(p, 0) >= min_control and hr <= max_hers_rate and cr >= ratio * max(hr, 0.5):
            seen.add(p)
            is_known = p in known
            out.append({"phrase": p, "kind": "phrase", "setting": "EXTRA_PHRASE: review", "hers_count": hc.get(p, 0), "control_count": cc[p],
                        "hers_per_10k": round(hr, 1), "control_per_10k": round(cr, 1),
                        "confidence": ("medium" if h_words >= 20000 else "provisional") if is_known else "low",
                        "source": "known AI tell" if is_known else "discovered: check it is a style habit, not a topic"})
    # keep the shortest phrase: drop any proposed phrase that contains another proposed phrase
    phrases = [r["phrase"] for r in out if r["kind"] == "phrase"]
    out = [r for r in out if r["kind"] != "phrase" or not any(r["phrase"] != q and q in r["phrase"] for q in phrases)]
    out.sort(key=lambda r: (r["kind"] != "em_dash", -(r.get("control_count") or 0)))
    for i, r in enumerate(out, 1):
        r["id"] = f"r{i}"
        r["status"] = "proposed"
    return out

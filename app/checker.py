"""Check a draft against a profile and return a result an agent or a person can act on.

Deterministic: no network, no model, no randomness. The result says how the text compares with
the profile. It never says who or what wrote the text.
"""
import hashlib
import re

from . import engine, funcwords, packs

SHORT_ADVISORY = 100   # below this many words the result is advisory
PHRASE_ONLY = 30       # below this many words only phrase and sentence rules mean anything

WEIGHTS = {"block": 15, "review": 4, "drift": 3}

DIRECTIONS = {
    "mean_sentence_words": ("Sentences run longer than this voice. Shorten them.", "Sentences run shorter than this voice. Join a few."),
    "pct_short_le5": ("Too many very short sentences. Join some.", "Too few short sentences."),
    "pct_long_ge30": ("Too many very long sentences. Split them.", "Too few long sentences."),
    "comma_per_sentence": ("More commas per sentence than this voice. Simplify the structure.", "Fewer commas per sentence than this voice."),
    "hedge_per_100w": ("More hedging than this voice. State things directly.", "Less hedging than this voice."),
    "boost_per_100w": ("More intensifiers than this voice. Cut them.", "Fewer intensifiers than this voice."),
    "first_sg_per_100w": ("More first person (I, my) than this voice. Speak to the reader as 'you'.", "Less first person than this voice."),
}

CODE = {"PASS": 0, "REVIEW": 1, "BLOCK": 2}


def _line_starts(text: str) -> list:
    out, pos = [0], 0
    for line in text.split("\n"):
        pos += len(line) + 1
        out.append(pos)
    return out


def _needle(hit: dict):
    rule, msg = hit["rule"], hit.get("message", "")
    if rule == "EM_DASH":
        return re.compile(r"—|(?<=\S) -- (?=\S)")
    m = re.search(r"'([^']{2,60})'", msg)
    if m and rule not in ("EMPTY_INTENSIFIER_X",):
        return re.compile(r"(?<![^\W\d_])" + re.escape(m.group(1)).replace(r"\ ", r"\s+") + r"(?![^\W\d_])", re.IGNORECASE)
    ex = (hit.get("excerpt") or "").strip()
    if len(ex) >= 8:
        return re.compile(re.escape(ex[:24]).replace(r"\ ", r"\s+"), re.IGNORECASE)
    return None


def locate(text: str, starts: list, hit: dict) -> dict:
    """Character span for a hit. 'exact' when the matched words are found, otherwise the whole line."""
    ln = max(1, min(hit["line"], len(starts) - 1))
    lo = starts[ln - 1]
    hi = starts[min(ln + 40, len(starts) - 1)]
    pat = _needle(hit)
    if pat:
        m = pat.search(text, lo, hi)
        if m:
            return {"start": m.start(), "end": m.end(), "line": ln, "col": m.start() - lo + 1, "precision": "exact"}
    return {"start": lo, "end": max(lo, starts[ln] - 1), "line": ln, "col": 1, "precision": "line"}


def score_of(counts_block: int, counts_review: int, drift: int, words: int) -> int:
    penalty = (WEIGHTS["block"] * counts_block + WEIGHTS["review"] * counts_review + WEIGHTS["drift"] * drift) * 100.0 / max(words, 100)
    return max(0, round(100 - penalty))


def check(profile: dict, text: str, register: str = None, min_score: int = None, packs_dir=None, pack_names=None) -> dict:
    merged = packs.apply(profile, pack_names, packs_dir)
    prep = engine.prepare(merged)
    reg_names = list((merged.get("registers") or {}).keys())
    reg_note = None
    if register and register not in reg_names:
        reg_note = f"No profile for register '{register}'. Used '{prep.default_register}'."
        register = None
    raw = engine.run_raw(prep, text, register)
    advice = packs.advice_hits(text, merged.get("advice_phrases", []))
    starts = _line_starts(text)
    words = raw["word_count"]
    hits = []
    for h in raw["hits"]:
        item = dict(h)
        item["span"] = locate(text, starts, h)
        item["fix"] = h.get("message", "")
        hits.append(item)
    drift = []
    for d in raw["drift"]:
        item = dict(d)
        key = d["metric"]
        target = d["target"]
        v = d["observed"]
        up, down = DIRECTIONS.get(key, ("Above this voice's range.", "Below this voice's range."))
        if isinstance(target, list):
            above = v > target[1]
            item["allowed"] = target
            item["off_by"] = round(v - target[1], 3) if above else round(target[0] - v, 3)
        else:
            above = v > target
            item["allowed"] = [None, target]
            item["off_by"] = round(v - target, 3)
        item["direction"] = "decrease" if above else "increase"
        item["fix"] = up if above else down
        drift.append(item)
    cluster = packs.cluster_hits(text, merged.get("clusters", []))
    for h in advice + cluster:   # pack hits carry a message but no fix; every hit gets one, like engine hits
        h.setdefault("fix", h.get("message", ""))
    hits.extend(advice)
    hits.extend(cluster)
    hits.sort(key=lambda h: (h["line"], h["rule"]))
    blocks = sum(1 for h in hits if h["severity"] == "block")
    reviews = sum(1 for h in hits if h["severity"] == "review")
    score = score_of(blocks, reviews, len(drift), words)
    verdict = raw["verdict"]
    if cluster and verdict == "PASS":
        verdict = "REVIEW"   # a cluster can ask for a look; it never blocks
    code = CODE[verdict]
    if min_score is not None and score < min_score:
        code = max(code, 1)
    advisory = words < SHORT_ADVISORY
    voice = raw.get("voice", "this profile")
    result = {
        "engine_version": engine.ENGINE_VERSION,
        "profile_hash": prep.hash,
        "register": raw["register"],
        "words": words,
        "verdict": verdict,
        "score": score,
        "exit_code": code,
        "advisory": advisory,
        "phrase_rules_only": words < PHRASE_ONLY,
        "counts": raw["counts"],
        "hits": hits,
        "drift": drift,
        "statement": (f"This text {'matches' if verdict == 'PASS' else 'departs from'} the '{voice}' profile on the checks run. "
                      "It does not show who or what wrote the text."),
        "text_sha256": hashlib.sha256(text.encode()).hexdigest(),
    }
    tm = merged.get("penprint") or {}
    rmeta = (tm.get("registers") or {}).get(raw["register"])
    if rmeta is not None:
        result["register_provisional"] = not rmeta["reliable"]
    sd = funcwords.distance(text, tm.get("funcwords") or {})
    if sd is not None:
        result["style_distance"] = sd
    if reg_note:
        result["register_note"] = reg_note
    if advisory:
        result["note"] = (f"Only {words} words. Averages are not checked below 150 words and this result is advisory."
                          if words >= PHRASE_ONLY else f"Only {words} words. Only phrase and sentence rules ran. Treat this as advisory.")
    return result

"""Fast in-process checker.

Runs the vendored write-like-me checker inside this process instead of starting Python for every
check. The vendored files stay unmodified. Three speed-ups are applied at import time and none of
them changes a result (tests/test_engine.py compares against the original subprocess path):

1. sentence splitting is cached (one draft was split 11 times),
2. phrase patterns are compiled once, not on every call,
3. a profile is prepared once (hashed, merged with its rule packs) and reused.

No network, no randomness, no model. The same text and profile always give the same result.
"""
import functools
import hashlib
import json
import re
import sys
from collections import OrderedDict
from pathlib import Path

VENDOR = Path(__file__).resolve().parent.parent / "third_party" / "write_like_me"
if str(VENDOR) not in sys.path:
    sys.path.insert(0, str(VENDOR))

import stylometry  # noqa: E402
import voice_check  # noqa: E402
import voice_rules  # noqa: E402
import voice_rules_reader  # noqa: E402
import voice_segment  # noqa: E402
from voice_rules import Hit, _excerpt, _in_quotes  # noqa: E402

ENGINE_VERSION = "1"
_ORIG_SPLIT = stylometry.split_sentences
_ORIG_TOKENIZE = stylometry.tokenize_words


# --- speed-ups (result-identical) ---

@functools.lru_cache(maxsize=2048)
def _split_cached(text: str) -> tuple:
    return tuple(_ORIG_SPLIT(text))


def _split_sentences(text: str) -> list:
    return list(_split_cached(text))


@functools.lru_cache(maxsize=4096)
def _phrase_re(phrase: str):
    return re.compile(r"(?<![^\W\d_])" + re.escape(phrase.lower()) + r"(?![^\W\d_])")


def _phrase_hits(segs, phrases, rule, severity, message, kinds=voice_rules.PROSE_KINDS):
    # same loops and order as the original; only the compiled pattern is cached
    hits = []
    for seg in segs:
        if seg.kind not in kinds:
            continue
        low = seg.text.lower()
        for phrase in phrases:
            if phrase.lower() not in low:  # cannot match, so skip the regex
                continue
            for m in _phrase_re(phrase).finditer(low):
                if _in_quotes(seg.text, m.start()):
                    continue
                if rule == "EMPTY_INTENSIFIER" and voice_rules.MANNER_AFTER.match(low, m.end()):
                    continue
                hits.append(Hit(rule, severity, seg.line, _excerpt(seg.text, m.start()), message % phrase))
    return hits


@functools.lru_cache(maxsize=2048)
def _tokens_cached(text: str) -> tuple:
    return tuple(_ORIG_TOKENIZE(text))


def _tokenize_words(text: str) -> list:
    return list(_tokens_cached(text))


def _adjective_hits(segs, words, rule, severity, lang="en"):
    # same as the original; a word that is not in the text at all cannot match, so skip its regex
    tail = r"(?:e|er|es|en|em)?\b" if lang == "de" else r"\s+(?=[A-Za-z])"
    hits = []
    for seg in segs:
        if seg.kind not in voice_rules.PROSE_KINDS + ("heading",):
            continue
        low = seg.text.lower()
        for word in words:
            if word.lower() not in low:
                continue
            for m in _adj_re(word, tail).finditer(seg.text):
                before = seg.text[max(0, m.start() - 14):m.start()].lower()
                if word == "significant" and "statistically" in before:
                    continue
                if _in_quotes(seg.text, m.start()):
                    continue
                hits.append(Hit(rule, severity, seg.line, _excerpt(seg.text, m.start()),
                                "'%s' asserts a judgment. Replace it with the fact that earns it." % word))
    return hits


@functools.lru_cache(maxsize=4096)
def _adj_re(word: str, tail: str):
    return re.compile(r"\b" + re.escape(word) + tail, re.IGNORECASE)


_ORIG_TAGLINE = voice_rules_reader._is_tagline


def _is_tagline(text):
    # the original returns False for anything with more than TAGLINE_MAX_WORDS words; skip its slow character loop
    if len(text.split()) > voice_rules_reader.TAGLINE_MAX_WORDS:
        return False
    return _ORIG_TAGLINE(text)


_patched = False


def _patch() -> None:
    global _patched
    if _patched:
        return
    # each module imported the splitter by name, so each name is replaced
    for mod in (stylometry, voice_segment, voice_check, voice_rules):
        for name in ("split_sentences", "sentences_of"):
            if hasattr(mod, name):
                setattr(mod, name, _split_sentences)
    for mod in (stylometry, voice_check, voice_rules_reader):
        if hasattr(mod, "tokenize_words"):
            mod.tokenize_words = _tokenize_words
    voice_rules._phrase_hits = _phrase_hits
    voice_rules._adjective_hits = _adjective_hits
    voice_rules_reader._is_tagline = _is_tagline
    _patched = True


_patch()


# --- prepared profiles ---

def profile_hash(profile: dict) -> str:
    return hashlib.sha256(json.dumps(profile, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:16]


class Prepared:
    __slots__ = ("profile", "hash", "registers", "default_register")

    def __init__(self, profile: dict):
        self.profile = profile
        self.hash = profile_hash(profile)
        self.registers = list((profile.get("registers") or {}).keys())
        self.default_register = profile.get("default_register") or (self.registers[0] if self.registers else "default")


_prep: "OrderedDict[str, Prepared]" = OrderedDict()
_results: "OrderedDict[tuple, dict]" = OrderedDict()


def prepare(profile: dict) -> Prepared:
    h = profile_hash(profile)
    p = _prep.get(h)
    if p is None:
        p = Prepared(profile)
        _prep[h] = p
        while len(_prep) > 64:
            _prep.popitem(last=False)
    else:
        _prep.move_to_end(h)
    return p


def run_raw(prep: Prepared, text: str, register: str = None) -> dict:
    """The vendored result, cached by (profile hash, register, text hash)."""
    reg = register or prep.default_register
    key = (prep.hash, reg, hashlib.sha256(text.encode()).hexdigest())
    hit = _results.get(key)
    if hit is not None:
        _results.move_to_end(key)
        return hit
    out = voice_check.check_text(text, prep.profile, reg)
    _results[key] = out
    while len(_results) > 512:
        _results.popitem(last=False)
    return out

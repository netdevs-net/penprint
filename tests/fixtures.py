"""Shared synthetic profile and drafts for engine tests."""
import random

from app import wlm

NOUNS = "cards table group song garden photo flower basket quiz puzzle blanket recipe ball paper scarf picture story game".split()
VERBS = "ask pick place hold read pass fold sort match name draw bring share try".split()

_profile = None


def hers(rng, n=14):
    return "\n".join(f"{rng.choice(VERBS).capitalize()} the {rng.choice(NOUNS)} and let the person {rng.choice(VERBS)} it with you." for _ in range(n))


def profile():
    global _profile
    if _profile is None:
        rng = random.Random(3)
        texts = {f"h{i}": hers(rng) for i in range(60)}
        built = wlm.build_profile(texts, "test", "default")
        p = built["profile"]
        p["bans"]["extra_phrases"] = ["rather than", "meaningful", "sense of"]
        _profile = p
    return _profile


def drafts():
    rng = random.Random(9)
    ai = "This is a meaningful activity — it fosters a sense of connection rather than isolation. Gently invite each person to try it. "
    return {
        "clean_short": hers(rng, 3),
        "clean_long": hers(rng, 60),
        "ai_short": ai,
        "ai_long": ai * 40,
        "markdown": "# Title\n\n" + hers(rng, 5) + "\n\n- " + ai + "\n\n```\ncode — here\n```\n",
        "quoted": 'She said "this is meaningful — truly" and then left. ' + hers(rng, 4),
    }

import json
import statistics
import time

import pytest

from app import engine, wlm
from tests import fixtures


def strip(r):
    r = dict(r)
    r.pop("draft", None)
    return r


@pytest.mark.parametrize("name", list(fixtures.drafts()))
def test_engine_matches_subprocess_checker(name):
    prof = fixtures.profile()
    text = fixtures.drafts()[name]
    slow = wlm.check_text(prof, text)
    fast = engine.run_raw(engine.prepare(prof), text)
    assert json.dumps(strip(fast), sort_keys=True) == json.dumps(strip(slow), sort_keys=True)


def test_deterministic_and_cache_safe():
    prof = fixtures.profile()
    prep = engine.prepare(prof)
    text = fixtures.drafts()["ai_long"]
    a = json.dumps(engine.run_raw(prep, text), sort_keys=True)
    engine._results.clear()
    b = json.dumps(engine.run_raw(prep, text), sort_keys=True)
    assert a == b


def test_prepare_reuses_profile():
    prof = fixtures.profile()
    assert engine.prepare(prof) is engine.prepare(json.loads(json.dumps(prof)))


@pytest.mark.parametrize("name,limit_ms", [("clean_short", 15), ("clean_long", 40), ("ai_long", 60)])
def test_speed_budget(name, limit_ms):
    prep = engine.prepare(fixtures.profile())
    text = fixtures.drafts()[name]
    times = []
    for i in range(30):
        engine._results.clear()  # measure real work, not the result cache
        t = time.perf_counter()
        engine.run_raw(prep, text + " " * (i % 2))
        times.append((time.perf_counter() - t) * 1000)
    assert statistics.median(times) < limit_ms, statistics.median(times)


POOL = ["You can set the table with bright cloth.", "This is a powerful and robust idea.", "It is statistically significant, but a significant step too.",
        "Quiet joy", "Gentle connection", "7 tips", "Honestly, that said, it fosters a sense of calm rather than rush.", "We delve into the journey together.",
        '"This is meaningful," she said.', "Ask the group; pick a card; read it aloud.", "Is it a game? Yes!", "Not only fun, but also useful.",
        "# A heading", "- a bullet about a gentle walk", "1, 2, and 3.", "In conclusion, it works beautifully.", "Great question, let me know if that helps.",
        "Short. Very short. So short. Right.", "Tapestry of innovative, groundbreaking, cutting-edge ideas."]


def test_fuzz_engine_matches_subprocess_on_random_drafts():
    import random
    rng = random.Random(11)
    prof = fixtures.profile()
    prof = dict(prof, bans=dict(prof["bans"], extra_phrases=prof["bans"]["extra_phrases"] + ["gentle", "journey"]))
    for _ in range(25):
        blocks = []
        for _ in range(rng.randint(2, 9)):
            blocks.append(" ".join(rng.choice(POOL) for _ in range(rng.randint(1, 9))))
        text = "\n\n".join(blocks)
        slow, fast = wlm.check_text(prof, text), engine.run_raw(engine.prepare(prof), text)
        assert json.dumps(strip(fast), sort_keys=True) == json.dumps(strip(slow), sort_keys=True), text


def test_speed_budget_realistic_1000_words():
    prep = engine.prepare(fixtures.profile())
    para = "You can set the table with bright cloth. Ask each person to pick a color and name it out loud. Then pass the basket to the next person. " * 4
    text = "\n\n".join(para for _ in range(8))
    times = []
    for i in range(30):
        engine._results.clear()
        t = time.perf_counter()
        engine.run_raw(prep, text + " " * (i % 2))
        times.append((time.perf_counter() - t) * 1000)
    assert statistics.median(times) < 5, statistics.median(times)

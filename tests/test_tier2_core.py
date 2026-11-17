import random

from fastapi.testclient import TestClient

from app import checker, funcwords
from app.main import app
from tests import fixtures
from tests.test_api import BOILER, H, NOUNS, VERBS, create, hers_text

c = TestClient(app)


def journal_text(rng):
    return " ".join(f"Today I {rng.choice(VERBS)} the {rng.choice(NOUNS)} with my friend while we talked for a long time about how the week had gone and what we hoped to do next." for _ in range(8)) + "\n" + BOILER


def corpus():
    rng = random.Random(5)
    docs = [{"id": f"h{i}", "title": "t", "text": hers_text(rng), "date": "2017-06-01", "modified": "2017-06-01", "categories": ["activity"]} for i in range(50)]
    docs += [{"id": f"j{i}", "title": "t", "text": journal_text(rng), "date": "2017-06-01", "modified": "2017-06-01", "categories": ["journal"]} for i in range(30)]
    return docs


def build(**extra):
    cid = create(corpus())["corpus_id"]
    docs = c.get(f"/v1/corpora/{cid}", headers=H).json()["docs"]
    c.put(f"/v1/corpora/{cid}/labels", headers=H, json={"labels": {d["id"]: "hers" for d in docs}})
    r = c.post("/v1/profiles", headers=H, json={"corpus_id": cid, "name": "t", "register_by_category": {"journal": "journal"}, **extra})
    assert r.status_code == 200, r.text
    return r.json()


def test_separate_registers_are_built_and_flagged_provisional():
    p = build()
    assert set(p["registers"]) == {"default", "journal"} and p["registers"]["journal"]["reliable"] is False
    prof = c.get(f"/v1/profiles/{p['profile_id']}", headers=H).json()["profile"]
    assert "journal" in prof["registers"] and "default" in prof["registers"]
    diary = journal_text(random.Random(8)) * 2
    j = c.post(f"/v1/profiles/{p['profile_id']}/check", headers=H, json={"text": diary, "register": "journal"}).json()
    d = c.post(f"/v1/profiles/{p['profile_id']}/check", headers=H, json={"text": diary, "register": "default"}).json()
    assert j["register"] == "journal" and j["register_provisional"] is True
    assert any(x["metric"] == "first_sg_per_100w" for x in d["drift"])      # journal voice drifts from the activity register
    assert not any(x["metric"] == "first_sg_per_100w" for x in j["drift"])  # and fits its own


def test_unknown_register_falls_back_with_a_note():
    p = build()
    r = c.post(f"/v1/profiles/{p['profile_id']}/check", headers=H, json={"text": "Ask the group to pick a card.", "register": "nope"}).json()
    assert r["register"] == "default" and "No profile for register 'nope'" in r["register_note"]


def test_function_word_distance_is_reported_only_and_separates_styles():
    rng = random.Random(2)
    model = funcwords.fit([fixtures.hers(rng, 40) for _ in range(12)])
    assert model and model["train_chunks"] >= 8
    own = funcwords.distance(fixtures.hers(random.Random(77), 60), model)
    other = funcwords.distance(journal_text(random.Random(1)) * 3, model)
    assert own["reported_only"] and own["status"] == "within_range"
    assert other["value"] > own["value"]
    assert funcwords.distance("too short", model)["status"] == "too_short"
    p = build()
    res = c.post(f"/v1/profiles/{p['profile_id']}/check", headers=H, json={"text": journal_text(random.Random(3)) * 2}).json()
    assert res["style_distance"]["reported_only"] is True
    # the verdict never depends on it
    prof = fixtures.profile()
    prof2 = dict(prof, penprint={"funcwords": model})
    text = fixtures.drafts()["clean_long"]
    assert checker.check(prof, text)["verdict"] == checker.check(prof2, text)["verdict"]


def test_function_word_range_is_calibrated_by_length():
    model = funcwords.fit([fixtures.hers(random.Random(4), 40) for _ in range(14)])
    cal = model["calib"]
    assert cal["150"]["p90"] >= cal["250"]["p90"] >= cal["400"]["p90"]
    short = funcwords.distance(fixtures.hers(random.Random(6), 16), model)
    long_ = funcwords.distance(fixtures.hers(random.Random(6), 60), model)
    assert short["range_p90"] >= long_["range_p90"]
    old = {k: model[k] for k in ("words", "mean", "sd", "train_chunks", "train_median", "train_p90")}  # model saved by v0.2.0
    assert funcwords.distance(fixtures.hers(random.Random(6), 20), old)["status"] in ("within_range", "above_range")

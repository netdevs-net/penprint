import random

import pytest
from fastapi.testclient import TestClient

from app.main import app

H = {"Authorization": "Bearer test-token"}
c = TestClient(app)

NOUNS = "cards table group song garden photo flower basket quiz puzzle blanket recipe ball paper scarf picture story game".split()
VERBS = "ask pick place hold read pass fold sort match name draw bring share try".split()
BOILER = "Join our weekly newsletter today and get new activities in your inbox every Monday."


def hers_text(rng):
    out = []
    for _ in range(14):
        out.append(f"{rng.choice(VERBS).capitalize()} the {rng.choice(NOUNS)} and let the person {rng.choice(VERBS)} it with you.")
    out.append(f"If they are stuck, {rng.choice(VERBS)} the {rng.choice(NOUNS)} again.")
    return "\n".join(out) + "\n" + BOILER


def ai_text(rng):
    s = "This is a meaningful activity — it fosters a sense of connection rather than isolation. "
    return (s + f"Gently invite each person to {rng.choice(VERBS)} the {rng.choice(NOUNS)}. ") * 5 + "\n" + BOILER


def make_corpus(n_hers=70, n_ai=14):
    rng = random.Random(1)
    docs = [{"id": f"h{i}", "title": f"Hers {i}", "text": hers_text(rng), "date": "2017-06-01", "modified": "2017-06-01"} for i in range(n_hers)]
    docs += [{"id": f"a{i}", "title": f"AI {i}", "text": ai_text(rng), "date": "2017-06-01", "modified": "2024-03-01"} for i in range(n_ai)]
    return docs


def create(docs, **cfg):
    r = c.post("/v1/corpora", headers=H, json={"name": "t", "source": {"type": "texts", "docs": docs}, "config": cfg})
    assert r.status_code == 200, r.text
    return r.json()


def test_auth_required():
    assert c.get("/v1/corpora/" + "0" * 32).status_code == 401
    assert c.get("/v1/corpora/" + "0" * 32, headers={"Authorization": "Bearer nope"}).status_code == 401
    assert c.get("/healthz").status_code == 200


def test_wordpress_source_blocks_private_host(monkeypatch):
    monkeypatch.delenv("VE_ALLOW_PRIVATE_HOSTS")
    r = c.post("/v1/corpora", headers=H, json={"name": "t", "source": {"type": "wordpress", "base_url": "https://127.0.0.1", "username": "u", "app_password": "p"}})
    assert r.status_code == 400


def test_full_flow_label_build_review_approve_check():
    made = create(make_corpus(), other_author_names=["Nora"])
    assert made["boilerplate_lines_removed"] >= 1
    assert made["suggested_labels"].get("ai_assisted") == 14
    cid = made["corpus_id"]
    docs = c.get(f"/v1/corpora/{cid}", headers=H).json()["docs"]
    assert all("newsletter" not in d.get("text", "") for d in docs)
    labels = {d["id"]: ("hers" if d["id"].startswith("h") else "ai_assisted") for d in docs}
    assert c.put(f"/v1/corpora/{cid}/labels", headers=H, json={"labels": labels}).status_code == 200
    r = c.post("/v1/profiles", headers=H, json={"corpus_id": cid, "name": "test-voice"})
    assert r.status_code == 200, r.text
    p = r.json()
    assert p["words"] >= 5000 and p["reliable"] is False
    ev = p["evaluation"]
    assert ev["heldout_hers"]["BLOCK"] == 0
    assert ev["ai_assisted"]["BLOCK"] == ev["ai_assisted"]["n"]
    phrases = {x["phrase"] for x in p["candidate_rules"]}
    assert "meaningful" in phrases
    ids = [x["id"] for x in p["candidate_rules"]]
    # nothing is a rule until approved
    pid = p["profile_id"]
    assert "meaningful" not in (c.get(f"/v1/profiles/{pid}", headers=H).json()["profile"]["bans"].get("extra_phrases") or [])
    r = c.post(f"/v1/profiles/{pid}/rules", headers=H, json={"approve": ids, "approved_by": "owner"})
    assert r.status_code == 200 and r.json()["profile_valid"] is True
    prof = c.get(f"/v1/profiles/{pid}", headers=H).json()
    assert "meaningful" in prof["profile"]["bans"]["extra_phrases"]
    assert prof["approvals"][0]["by"] == "owner"
    bad = c.post(f"/v1/profiles/{pid}/check", headers=H, json={"text": "It is a meaningful moment — rather than rush, wait."}).json()
    assert bad["verdict"] == "BLOCK"
    good = c.post(f"/v1/profiles/{pid}/check", headers=H, json={"text": "Ask the group to pick a card and read it aloud with you. If they are stuck, ask again."}).json()
    assert good["verdict"] != "BLOCK"


def test_too_few_words_refused():
    made = create(make_corpus(n_hers=5, n_ai=0))
    cid = made["corpus_id"]
    r = c.post("/v1/profiles", headers=H, json={"corpus_id": cid, "name": "x", "use_suggestions": True})
    assert r.status_code == 422 and "5000" in r.text


def test_unknown_ids_rejected():
    assert c.get("/v1/corpora/not-an-id", headers=H).status_code == 404
    made = create(make_corpus(n_hers=10, n_ai=0))
    r = c.put(f"/v1/corpora/{made['corpus_id']}/labels", headers=H, json={"labels": {"zzz": "hers"}})
    assert r.status_code == 422


def test_not_hers_documents_are_scored_but_never_mined():
    rng = random.Random(3)
    docs = make_corpus(n_hers=70, n_ai=0)
    docs += [{"id": f"n{i}", "title": "Other writer", "text": "\n".join(f"I think I am happy about the {rng.choice(NOUNS)} number {i}-{k}. I am sure I like it." for k in range(10)), "date": "2017-06-01", "modified": "2017-06-01"} for i in range(12)]
    cid = create(docs)["corpus_id"]
    labels = {d["id"]: ("hers" if d["id"].startswith("h") else "not_hers") for d in docs}
    c.put(f"/v1/corpora/{cid}/labels", headers=H, json={"labels": labels})
    p = c.post("/v1/profiles", headers=H, json={"corpus_id": cid, "name": "v"}).json()
    assert "not_hers" in p["evaluation"]
    assert p["candidate_rules"] == []

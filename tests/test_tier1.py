import json

from fastapi.testclient import TestClient

from app import checker, cli, packs
from app.main import app
from tests import fixtures
from tests.test_api import H, create, make_corpus

c = TestClient(app)
TXT_AI = "It is a meaningful moment — and it fosters a sense of calm rather than rush. " * 3


def test_hits_have_exact_spans():
    text = "Ask the group to pick a card.\n\nThis is a meaningful step — truly.\n"
    res = checker.check(fixtures.profile(), text)
    by = {h["rule"]: h for h in res["hits"]}
    d = by["EM_DASH"]["span"]
    assert text[d["start"]:d["end"]] == "—" and d["precision"] == "exact" and d["line"] == 3
    m = by["EXTRA_PHRASE"]["span"]
    assert text[m["start"]:m["end"]].lower() == "meaningful"


def test_verdict_score_exit_and_min():
    prof = fixtures.profile()
    good = checker.check(prof, fixtures.drafts()["clean_long"])
    bad = checker.check(prof, TXT_AI)
    assert good["exit_code"] == 0 and bad["exit_code"] == 2 and bad["score"] < good["score"]
    assert checker.check(prof, fixtures.drafts()["clean_long"], min_score=101)["exit_code"] == 1


def test_wording_never_claims_authorship_and_short_text_is_advisory():
    res = checker.check(fixtures.profile(), "It is meaningful.")
    assert res["advisory"] and res["phrase_rules_only"] and "advisory" in res["note"]
    assert "does not show who or what wrote" in res["statement"]
    assert "written by AI" not in json.dumps(res)


def test_drift_has_direction_and_distance():
    long_sentences = " ".join(["Please take the time to ask each person in the group to carefully select one of the many colorful cards from the pile on the table before you begin."] * 20)
    res = checker.check(fixtures.profile(), long_sentences)
    ms = [d for d in res["drift"] if d["metric"] == "mean_sentence_words"]
    assert ms and ms[0]["direction"] == "decrease" and ms[0]["off_by"] > 0 and "Shorten" in ms[0]["fix"]


def test_cli_exit_codes(tmp_path, capsys):
    pf = tmp_path / "p.json"
    pf.write_text(json.dumps(fixtures.profile()))
    good, bad = tmp_path / "g.md", tmp_path / "b.md"
    good.write_text(fixtures.drafts()["clean_long"])
    bad.write_text(TXT_AI)
    assert cli.main(["check", str(good), "--profile", str(pf)]) == 0
    assert cli.main(["check", str(bad), "--profile", str(pf)]) == 2
    assert cli.main(["check", str(good), "--profile", str(pf), "--min", "101"]) == 1
    assert cli.main(["check", str(tmp_path / "nope.md"), "--profile", str(pf)]) == 3
    capsys.readouterr()
    cli.main(["check", str(bad), "--profile", str(pf), "--json"])
    assert json.loads(capsys.readouterr().out)["verdict"] == "BLOCK"


def test_packs_block_and_advice_only():
    prof = fixtures.profile()
    text = "Ask the group to help the elderly. Furthermore, ask them to pick a card."
    plain = checker.check(prof, text)
    with_pack = checker.check(prof, text, pack_names=["base", "senior-care"])
    assert "EXTRA_PHRASE" not in plain["counts"] and with_pack["counts"].get("EXTRA_PHRASE", 0) >= 1
    advice = [h for h in with_pack["hits"] if h["rule"] == "ADVICE_PHRASE"]
    assert advice and all(h["severity"] == "info" for h in advice)
    assert with_pack["profile_hash"] != plain["profile_hash"]
    assert {p["name"] for p in packs.available()} >= {"base", "senior-care"}


def test_api_log_override_and_ai_text_never_trains():
    cid = create(make_corpus())["corpus_id"]
    docs = c.get(f"/v1/corpora/{cid}", headers=H).json()["docs"]
    labels = {d["id"]: ("hers" if d["id"].startswith("h") else "ai_assisted") for d in docs}
    c.put(f"/v1/corpora/{cid}/labels", headers=H, json={"labels": labels})
    p = c.post("/v1/profiles", headers=H, json={"corpus_id": cid, "name": "t", "packs": ["base"]}).json()
    assert not any(i.startswith("a") for i in p["built_from"]["doc_ids"]) and p["built_from"]["labels"] == ["hers"]
    assert c.post("/v1/profiles", headers=H, json={"corpus_id": cid, "name": "t", "packs": ["nope"]}).status_code == 422
    pid = p["profile_id"]
    secret = "Ask the group about the secret garden plan."
    r = c.post(f"/v1/profiles/{pid}/check", headers=H, json={"text": secret}).json()
    log = c.get(f"/v1/profiles/{pid}/log", headers=H).json()["entries"]
    assert log[0]["check_id"] == r["check_id"] and log[0]["text_sha256"] == r["text_sha256"]
    assert "secret garden" not in json.dumps(log)
    assert c.post(f"/v1/profiles/{pid}/checks/{r['check_id']}/override", headers=H, json={"by": "owner", "reason": "ok for this post"}).status_code == 200
    assert c.post(f"/v1/profiles/{pid}/checks/{'0' * 32}/override", headers=H, json={"by": "owner", "reason": "ok for this post"}).status_code == 404
    assert c.get(f"/v1/profiles/{pid}/log", headers=H).json()["entries"][-1]["type"] == "override"

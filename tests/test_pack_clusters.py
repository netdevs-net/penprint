import json

from app import checker, packs, wlm
from app.cli import render


def _profile():
    return wlm.build_profile({"a": "Short plain sentences. " * 400}, "t", "default")["profile"]


def _packs_dir(tmp_path):
    (tmp_path / "plain.json").write_text(json.dumps({
        "name": "plain", "version": "1", "description": "test pack",
        "advice_phrases": ["arguably"],
        "clusters": [{"name": "abstract", "min": 3, "phrases": ["seamless", "robust", "journey", "unlock"],
                      "message": "Three abstract words. Name the actual thing."}],
    }), encoding="utf-8")
    return tmp_path


TEXT = "Arguably a seamless journey through a robust door. We unlock it. " * 3


def test_cluster_from_pack_asks_for_review_never_blocks(tmp_path):
    res = checker.check(_profile(), TEXT, packs_dir=_packs_dir(tmp_path), pack_names=["plain"])
    hit = next(h for h in res["hits"] if h["rule"] == "PHRASE_CLUSTER")
    assert hit["severity"] == "review"
    assert res["verdict"] != "PASS"


def test_below_min_does_nothing(tmp_path):
    res = checker.check(_profile(), "A seamless door and a robust lock. Copy the file. " * 3,
                        packs_dir=_packs_dir(tmp_path), pack_names=["plain"])
    assert not any(h["rule"] == "PHRASE_CLUSTER" for h in res["hits"])


def test_pack_hits_have_a_fix_and_render(tmp_path):
    res = checker.check(_profile(), TEXT, packs_dir=_packs_dir(tmp_path), pack_names=["plain"])
    pack = [h for h in res["hits"] if h["rule"] in ("ADVICE_PHRASE", "PHRASE_CLUSTER")]
    assert {h["rule"] for h in pack} == {"ADVICE_PHRASE", "PHRASE_CLUSTER"}
    assert all(h["fix"] for h in pack)
    out = render(res, "draft.md")
    assert "ADVICE_PHRASE" in out and "PHRASE_CLUSTER" in out


def test_render_tolerates_a_hit_without_fix():
    res = checker.check(_profile(), TEXT)
    res["hits"].append({"rule": "X", "severity": "info", "message": "plain message", "span": {"line": 1, "col": 1}})
    assert "plain message" in render(res, "draft.md")


def test_apply_merges_clusters(tmp_path):
    merged = packs.apply({"bans": {}}, ["plain"], _packs_dir(tmp_path))
    assert merged["clusters"][0]["name"] == "abstract"

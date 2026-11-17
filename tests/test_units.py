import httpx
import pytest

from app import cleaning, labels, mining, net, wp


def test_html_to_lines_drops_scripts_and_splits_blocks():
    lines = cleaning.html_to_lines("<p>One &amp; two.</p><script>x()</script><div>Three</div>")
    assert lines == ["One & two.", "Three"]


def test_boilerplate_found_by_frequency_and_structure_kept():
    docs = {str(i): ["Join our newsletter today", "Directions for Caregivers:", f"Unique line {i}"] for i in range(10)}
    bad = cleaning.find_boilerplate(docs)
    assert "join our newsletter today" in bad
    assert "directions for caregivers:" not in bad
    cleaned = cleaning.clean_docs(docs, bad)
    assert cleaned["3"] == ["Directions for Caregivers:", "Unique line 3"]


def test_label_suggestions():
    cfg = {"ai_cutoff": "2022-11-30", "other_author_names": ["Nora"], "min_words": 5}
    base = {"date": "2017-05-01", "modified": "2017-05-01", "categories": [], "text": "word " * 20}
    assert labels.suggest_label(base, cfg)[0] == "hers"
    assert labels.suggest_label({**base, "modified": "2024-02-01"}, cfg) == ("ai_assisted", ["modified_after_cutoff"])
    assert labels.suggest_label({**base, "text": "Written by Nora. " + "word " * 20}, cfg)[0] == "not_hers"
    assert labels.suggest_label({**base, "text": "During the pandemic " + "word " * 20}, cfg)[0] == "ai_assisted"
    assert labels.suggest_label({**base, "text": "short"}, cfg)[0] == "unknown"
    new = {**base, "date": "2025-01-10", "modified": "2025-01-10"}
    assert labels.suggest_label(new, cfg) == ("unknown", ["dated_after_cutoff"])


def test_mining_proposes_phrases_the_author_never_uses():
    hers = ["Put the cards on the table and ask the group to pick one. Chat about it."] * 30
    control = ["This is a meaningful activity — it fosters connection rather than isolation."] * 12
    rules = mining.mine(hers, control)
    phrases = {r["phrase"] for r in rules}
    assert "meaningful" in phrases and "rather than" in phrases and "—" in phrases
    assert all(r["status"] == "proposed" for r in rules)
    assert all(r["id"].startswith("r") for r in rules)


def test_mining_ignores_phrases_the_author_also_uses():
    hers = ["We often chat rather than rush."] * 30
    control = ["It is better to chat rather than rush."] * 12
    assert "rather than" not in {r["phrase"] for r in mining.mine(hers, control)}


def test_net_blocks_private_hosts_and_plain_http(monkeypatch):
    monkeypatch.delenv("VE_ALLOW_PRIVATE_HOSTS")
    monkeypatch.delenv("VE_ALLOW_HTTP")
    for url in ("http://example.com", "https://127.0.0.1", "https://localhost", "https://169.254.169.254/latest"):
        with pytest.raises(net.BlockedURL):
            net.check_url(url)


def test_wp_fetch_pages_auth_and_protected_posts_skipped():
    seen = {"auth": None}

    def handler(req: httpx.Request) -> httpx.Response:
        seen["auth"] = req.headers.get("authorization")
        if req.url.path.endswith("/categories"):
            return httpx.Response(200, json=[{"id": 5, "slug": "journal"}])
        page = int(req.url.params.get("page", "1"))
        if page == 1:
            return httpx.Response(200, json=[
                {"id": 1, "date": "2017-05-01T10:00:00", "modified": "2017-05-01T10:00:00", "slug": "a", "title": {"rendered": "A"}, "content": {"rendered": "<p>Body</p>", "protected": False}, "categories": [5]},
                {"id": 2, "date": "2017-05-02T10:00:00", "modified": "2017-05-02T10:00:00", "slug": "b", "title": {"rendered": "B"}, "content": {"rendered": "", "protected": True}, "categories": [5], "mp_gated": True},
            ])
        return httpx.Response(400, json={"code": "rest_post_invalid_page_number"})

    client = httpx.Client(transport=httpx.MockTransport(handler))
    got = wp.fetch_posts("https://example.com", "svc", "pw pw", per_page=2, client=client)
    assert [p["id"] for p in got["posts"]] == ["1"]
    assert got["protected_ids"] == [2]
    assert got["posts"][0]["categories"] == ["journal"]
    assert seen["auth"].startswith("Basic ")


def test_mining_never_proposes_topic_phrases():
    hers = ["Ask the group to pick a card and read it aloud."] * 30
    control = ["Great for problem solving and creative writing with older adults."] * 12
    assert mining.mine(hers, control) == []

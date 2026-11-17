import io
import json
import subprocess
import sys
from pathlib import Path

from fastapi.testclient import TestClient

from app import mcp, mcp_stdio
from app.main import app
from tests import fixtures
from tests.test_api import H, create, make_corpus

c = TestClient(app)
ROOT = Path(__file__).resolve().parent.parent
BAD = "It is a meaningful moment — and it fosters a sense of calm rather than rush. " * 3


def make_profile():
    cid = create(make_corpus())["corpus_id"]
    docs = c.get(f"/v1/corpora/{cid}", headers=H).json()["docs"]
    c.put(f"/v1/corpora/{cid}/labels", headers=H, json={"labels": {d["id"]: ("hers" if d["id"].startswith("h") else "ai_assisted") for d in docs}})
    return c.post("/v1/profiles", headers=H, json={"corpus_id": cid, "name": "t"}).json()["profile_id"]


def rpc(method, params=None, mid=1):
    r = c.post("/mcp", headers=H, json={"jsonrpc": "2.0", "id": mid, "method": method, "params": params or {}})
    return r


def test_mcp_http_tools_and_no_rule_approval():
    assert c.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "ping"}).status_code == 401
    assert rpc("initialize").json()["result"]["serverInfo"]["name"] == "penprint"
    names = {t["name"] for t in rpc("tools/list").json()["result"]["tools"]}
    assert names == {"check_draft", "get_profile", "list_profiles", "drift_report", "explain_hit"}
    assert not any("approve" in n or "rule" in n.replace("explain_hit", "") for n in names)
    assert c.post("/mcp", headers=H, json={"jsonrpc": "2.0", "method": "notifications/initialized"}).status_code == 202
    pid = make_profile()
    res = rpc("tools/call", {"name": "check_draft", "arguments": {"profile_id": pid, "text": BAD}}).json()["result"]
    out = json.loads(res["content"][0]["text"])
    assert out["verdict"] == "BLOCK" and out["check_id"]
    log = c.get(f"/v1/profiles/{pid}/log", headers=H).json()["entries"]
    assert log[-1]["via"] == "mcp" and "meaningful" not in json.dumps(log)
    lst = json.loads(rpc("tools/call", {"name": "list_profiles", "arguments": {}}).json()["result"]["content"][0]["text"])
    assert any(p["id"] == pid for p in lst["profiles"])
    unk = rpc("tools/call", {"name": "get_profile", "arguments": {"profile_id": "0" * 32}}).json()["result"]
    assert unk["isError"] is True
    assert rpc("nope").json()["error"]["code"] == -32601
    exp = json.loads(rpc("tools/call", {"name": "explain_hit", "arguments": {"rule": "em_dash"}}).json()["result"]["content"][0]["text"])
    assert "comma" in exp["explanation"]


def test_mcp_stdio_local_profile(tmp_path, monkeypatch):
    pf = tmp_path / "p.json"
    pf.write_text(json.dumps(fixtures.profile()))
    msgs = [{"jsonrpc": "2.0", "id": 1, "method": "initialize"}, {"jsonrpc": "2.0", "method": "notifications/initialized"},
            {"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": "check_draft", "arguments": {"text": BAD}}}]
    monkeypatch.setattr(sys, "stdin", io.StringIO("\n".join(json.dumps(m) for m in msgs) + "\n"))
    out = io.StringIO()
    monkeypatch.setattr(sys, "stdout", out)
    assert mcp_stdio.main(["--profile", str(pf)]) == 0
    lines = [json.loads(l) for l in out.getvalue().splitlines()]
    assert len(lines) == 2  # the notification gets no reply
    assert json.loads(lines[1]["result"]["content"][0]["text"])["verdict"] == "BLOCK"


def run_hook(tmp_path, file, env_extra=None):
    pf = tmp_path / "p.json"
    pf.write_text(json.dumps(fixtures.profile()))
    env = {"PATH": "/usr/bin:/bin", "PENPRINT_PROFILE": str(pf), "PENPRINT_CONTENT_DIR": str(tmp_path / "content"), **(env_extra or {})}
    ev = json.dumps({"tool_name": "Write", "tool_input": {"file_path": str(file)}})
    return subprocess.run([sys.executable, str(ROOT / "scripts" / "penprint_hook.py")], input=ev, capture_output=True, text=True, env=env)


def test_claude_code_hook(tmp_path):
    (tmp_path / "content").mkdir()
    bad, good, outside, py = tmp_path / "content" / "bad.md", tmp_path / "content" / "good.md", tmp_path / "other.md", tmp_path / "content" / "x.py"
    bad.write_text(BAD)
    good.write_text(fixtures.drafts()["clean_long"])
    outside.write_text(BAD)
    py.write_text(BAD)
    r = run_hook(tmp_path, bad)
    assert r.returncode == 2 and "EM_DASH" in r.stderr and "bad.md:1:" in r.stderr
    assert run_hook(tmp_path, good).returncode == 0
    assert run_hook(tmp_path, outside).returncode == 0 and run_hook(tmp_path, py).returncode == 0
    broken = run_hook(tmp_path, bad, {"PENPRINT_PROFILE": str(tmp_path / "missing.json")})
    assert broken.returncode == 0 and "skipped" in broken.stderr


def post(i, date, modified, text):
    return {"id": str(i), "title": f"Post {i}", "text": text, "date": date, "modified": modified}


def test_drift_report_is_incremental_and_has_ranges():
    pid = make_profile()
    clean = fixtures.drafts()["clean_long"]
    first = [post(i, "2024-01-05", "2024-01-05", clean) for i in range(6)] + [post(10 + i, "2024-03-05", "2024-03-05", BAD + clean) for i in range(6)]
    r = c.post(f"/v1/profiles/{pid}/drift/run", headers=H, json={"source": {"type": "texts", "docs": first}}).json()
    assert r["scored"] == 12 and r["cursor"] == "2024-03-05"
    # a re-run with the same posts adds no new rows
    r2 = c.post(f"/v1/profiles/{pid}/drift/run", headers=H, json={"source": {"type": "texts", "docs": first[:2]}}).json()
    assert r2["total_posts"] == 12
    rep = c.get(f"/v1/profiles/{pid}/drift", headers=H).json()
    m = {x["month"]: x for x in rep["months"]}
    assert m["2024-03"]["flags_per_1000_words"] > m["2024-01"]["flags_per_1000_words"]
    assert m["2024-03"]["blocked_share"] == 1.0 and m["2024-01"]["blocked_share"] == 0.0
    lo, hi = m["2024-03"]["flags_ci95"]
    assert lo <= m["2024-03"]["flags_per_1000_words"] <= hi
    assert rep["worst_posts"][0]["verdict"] == "BLOCK"
    assert all("text" not in p for p in rep["worst_posts"])
    drift_via_mcp = json.loads(rpc("tools/call", {"name": "drift_report", "arguments": {"profile_id": pid}}).json()["result"]["content"][0]["text"])
    assert drift_via_mcp["posts_scored"] == 12

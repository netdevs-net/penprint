#!/usr/bin/env python3
"""Claude Code PostToolUse hook: check a saved .md/.txt draft against a PenPrint profile.

Reads the hook JSON on stdin. If the file was written or edited, checks it and, when the verdict
is at or above PENPRINT_FAIL_ON (block|review, default block), prints the exact hits to stderr and
exits 2 so the agent sees them and fixes the draft. Otherwise exits 0 quietly.

Config (environment):
  PENPRINT_PROFILE      path to profile.json (local mode)
  PENPRINT_URL, PENPRINT_TOKEN, PENPRINT_PROFILE_ID   use a running PenPrint service instead (about 2 ms)
  PENPRINT_CONTENT_DIR  only check files under this folder (recommended)
  PENPRINT_FAIL_ON      block (default) or review
Add to .claude/settings.json:
  {"hooks": {"PostToolUse": [{"matcher": "Write|Edit", "hooks": [{"type": "command", "command": "python3 /path/to/penprint/scripts/penprint_hook.py"}]}]}}
"""
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))


def check_remote(text: str) -> dict:
    import httpx
    r = httpx.post(os.environ["PENPRINT_URL"].rstrip("/") + f"/v1/profiles/{os.environ['PENPRINT_PROFILE_ID']}/check",
                   headers={"Authorization": "Bearer " + os.environ.get("PENPRINT_TOKEN", "")}, json={"text": text}, timeout=10)
    r.raise_for_status()
    return r.json()


def check_local(text: str) -> dict:
    from app import checker
    return checker.check(json.loads(Path(os.environ["PENPRINT_PROFILE"]).read_text(encoding="utf-8")), text)


def main() -> int:
    try:
        event = json.load(sys.stdin)
    except ValueError:
        return 0
    path = (event.get("tool_input") or {}).get("file_path") or ""
    if not path.lower().endswith((".md", ".txt")):
        return 0
    folder = os.environ.get("PENPRINT_CONTENT_DIR")
    p = Path(path).resolve()
    if folder and Path(folder).resolve() not in p.parents:
        return 0
    try:
        text = p.read_text(encoding="utf-8")
        res = check_remote(text) if os.environ.get("PENPRINT_URL") else check_local(text)
    except Exception as e:  # a broken checker must never block the agent's work
        print(f"penprint: skipped ({type(e).__name__}: {e})", file=sys.stderr)
        return 0
    fail_on = os.environ.get("PENPRINT_FAIL_ON", "block").lower()
    bad = res["verdict"] == "BLOCK" or (fail_on == "review" and res["verdict"] == "REVIEW")
    if not bad:
        return 0
    from app.cli import render
    print(f"PenPrint check failed for {p.name}. Fix these, then save again:\n" + render(res, p.name), file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
"""Claude Code PostToolUse hook: check a saved .md/.txt draft against a PenPrint profile.

Opt-in by folder. The hook checks a file ONLY when it sits inside a folder you listed, so code,
project docs and anything unrelated to your published writing are never judged against a voice.
With no folder configured it does nothing at all.

Reads the hook JSON on stdin. If the file is in scope, checks it and, when the verdict is at or
above PENPRINT_FAIL_ON (block|review, default block), prints the exact hits to stderr and exits 2
so the agent sees them and fixes the draft. Otherwise exits 0 quietly.

Where it runs (at least one is required):
  PENPRINT_CONTENT_DIR  folder(s) to check, separated by ":" (";" on Windows)
  PENPRINT_SCOPE        path to a scope.json: {"roots": ["~/writing"], "exclude": ["~/writing/notes"]}
Inside a folder it still skips README, CLAUDE.md, AGENTS.md, CHANGELOG, LICENSE, SKILL.md and the
like, and anything under node_modules, dist, build, vendor, third_party, memory or .git.

Other config (environment):
  PENPRINT_PROFILE      path to profile.json (local mode)
  PENPRINT_URL, PENPRINT_TOKEN, PENPRINT_PROFILE_ID   use a running PenPrint service instead (about 2 ms)
  PENPRINT_FAIL_ON      block (default) or review
  PENPRINT_OFF=1        turn the hook off for one session
Add to .claude/settings.json:
  {"hooks": {"PostToolUse": [{"matcher": "Write|Edit", "hooks": [{"type": "command", "command": "python3 /path/to/penprint/scripts/penprint_hook.py"}]}]}}
"""
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

SKIP_NAMES = {"readme.md", "readme.txt", "claude.md", "agents.md", "changelog.md", "license.md", "license.txt",
              "contributing.md", "security.md", "skill.md", "memory.md"}
SKIP_PARTS = {"node_modules", "dist", "build", ".git", "vendor", "third_party", "memory"}


def scope():
    """(roots, excludes) from PENPRINT_CONTENT_DIR and PENPRINT_SCOPE. Empty roots means: check nothing."""
    roots, excludes = [], []
    for d in (os.environ.get("PENPRINT_CONTENT_DIR") or "").split(os.pathsep):
        if d.strip():
            roots.append(Path(d.strip()).expanduser().resolve())
    sp = os.environ.get("PENPRINT_SCOPE")
    if sp:
        try:
            cfg = json.loads(Path(sp).expanduser().read_text(encoding="utf-8"))
        except (OSError, ValueError):
            cfg = {}
        roots += [Path(r).expanduser().resolve() for r in cfg.get("roots") or []]
        excludes += [Path(e).expanduser().resolve() for e in cfg.get("exclude") or []]
    return roots, excludes


def in_scope(p: Path) -> bool:
    if p.name.lower() in SKIP_NAMES or SKIP_PARTS & set(p.parts):
        return False
    roots, excludes = scope()
    if not any(r == p or r in p.parents for r in roots):
        return False  # opt in, never opt out: no folder configured means no checking
    return not any(e == p or e in p.parents for e in excludes)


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
    if os.environ.get("PENPRINT_OFF") == "1":
        return 0
    try:
        event = json.load(sys.stdin)
    except ValueError:
        return 0
    path = (event.get("tool_input") or {}).get("file_path") or ""
    if not path.lower().endswith((".md", ".txt")):
        return 0
    p = Path(path).resolve()
    if not in_scope(p):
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

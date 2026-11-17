"""Local MCP server over stdio for one profile file: python -m app.mcp_stdio --profile profile.json"""
import argparse
import json
import sys
from pathlib import Path

from . import mcp


class LocalBackend(mcp.Backend):
    def __init__(self, profile_path: str, packs=None):
        prof = json.loads(Path(profile_path).read_text(encoding="utf-8"))
        self.rec = {"id": "local", "name": prof.get("voice", "local"), "register": prof.get("default_register") or "default", "profile": prof, "packs": packs or []}

    def default_id(self): return "local"
    def get(self, pid): return self.rec if pid == "local" else None
    def list(self): return [{"id": "local", "name": self.rec["name"]}]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--profile", required=True)
    ap.add_argument("--packs", default="")
    a = ap.parse_args(argv)
    be = LocalBackend(a.profile, [p for p in a.packs.split(",") if p])
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            resp = mcp.handle(json.loads(line), be)
        except ValueError:
            resp = {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "parse error"}}
        if resp is not None:
            sys.stdout.write(json.dumps(resp, ensure_ascii=False) + "\n")
            sys.stdout.flush()
    return 0


if __name__ == "__main__":
    sys.exit(main())

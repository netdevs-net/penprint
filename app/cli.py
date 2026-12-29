"""penprint check: score a draft from the command line. Exit 0 pass, 1 review, 2 block, 3 error.

  penprint check draft.md --profile profile.json --min 85
  cat draft.md | penprint check - --profile profile.json --json
"""
import argparse
import json
import sys
from pathlib import Path

from . import checker


def render(res: dict, name: str) -> str:
    lines = []
    for h in res["hits"]:
        s = h["span"]
        lines.append(f"{name}:{s['line']}:{s['col']}  {h['severity']:<6} {h['rule']:<20} {h.get('fix') or h.get('message', '')}  | {h.get('excerpt', '')}")
    for d in res["drift"]:
        lines.append(f"{name}  review drift {d['metric']}: {d['observed']} (allowed {d['allowed']}). {d['fix']}")
    lines.append(f"verdict={res['verdict']} score={res['score']} words={res['words']} register={res['register']} profile={res['profile_hash']}")
    if res.get("note"):
        lines.append("note: " + res["note"])
    lines.append(res["statement"])
    return "\n".join(lines)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="penprint")
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("check", help="check a draft against a profile")
    c.add_argument("file", help="path to a .md/.txt draft, or - for stdin")
    c.add_argument("--profile", required=True, help="profile.json")
    c.add_argument("--register")
    c.add_argument("--min", type=int, dest="min_score", help="fail (exit 1) if the score is below this")
    c.add_argument("--packs", help="comma-separated rule packs to apply")
    c.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    try:
        text = sys.stdin.read() if a.file == "-" else Path(a.file).read_text(encoding="utf-8")
        profile = json.loads(Path(a.profile).read_text(encoding="utf-8"))
        names = [p for p in (a.packs or "").split(",") if p] or None
        res = checker.check(profile, text, a.register, a.min_score, pack_names=names)
    except (OSError, ValueError, KeyError) as e:
        print(f"penprint: {e}", file=sys.stderr)
        return 3
    print(json.dumps(res, ensure_ascii=False, indent=2) if a.json else render(res, a.file if a.file != "-" else "<stdin>"))
    return res["exit_code"]


if __name__ == "__main__":
    sys.exit(main())

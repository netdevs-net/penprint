#!/usr/bin/env bash
# Write, check, fix loop. The checker is deterministic, so the loop converges.
# usage: examples/loop.sh profile.json "write a post about X" draft.md
set -euo pipefail
PROFILE="$1"; BRIEF="$2"; DRAFT="${3:-draft.md}"
claude -p "$BRIEF. Save it to $DRAFT. Plain sentences." >/dev/null
for i in 1 2 3 4 5; do
  if out=$(penprint check "$DRAFT" --profile "$PROFILE" --min 85); then echo "passed on round $i"; exit 0; fi
  claude -p "Fix these problems in $DRAFT and save it. Change only what is flagged:
$out" >/dev/null
done
echo "did not pass after 5 rounds; needs a person" >&2; exit 1

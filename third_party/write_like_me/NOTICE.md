# write-like-me (vendored, unmodified)

Source: https://github.com/Hiro-Inagawa/write-like-me, commit 91acc42eaf791649ef7894071956d7b09e56934e (3 Nov 2026).
Licence: MIT, see LICENSE in this folder. Only the `scripts/` Python files are included, with no changes.
Timbre builds profiles by running them as separate offline processes (`python -I`), and checks drafts by importing `voice_check` in-process (`app/engine.py`). The engine replaces three functions at runtime (sentence splitting is cached, phrase patterns are compiled once); the files on disk stay unmodified and `tests/test_engine.py` proves the results are identical.

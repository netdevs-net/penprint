"""Run the vendored write-like-me scripts as separate offline processes."""
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent.parent / "third_party" / "write_like_me"


def _run(args: list, input_text: str = None, timeout: int = 120) -> subprocess.CompletedProcess:
    env = {"PATH": os.environ.get("PATH", ""), "PYTHONIOENCODING": "utf-8"}
    return subprocess.run([sys.executable, "-I", *args], capture_output=True, text=True, input=input_text, timeout=timeout, env=env)


def build_profile(texts: dict, voice: str, register: str = "default") -> dict:
    """texts: id -> text. Returns {profile, words, warnings}."""
    with tempfile.TemporaryDirectory() as d:
        corpus = Path(d) / "corpus"
        corpus.mkdir()
        for i, t in texts.items():
            (corpus / f"{i}.md").write_text(t, encoding="utf-8")
        sty = Path(d) / "stylometry.json"
        r = _run([str(SCRIPTS / "stylometry.py"), str(corpus), "--register", register, "--output", str(sty), "--no-textstat", "--no-spacy"])
        if r.returncode != 0 or not sty.exists():
            raise RuntimeError("stylometry failed: " + (r.stderr or r.stdout)[-400:])
        warnings = [l for l in r.stderr.splitlines() if l.startswith("Warning")]
        prof = Path(d) / "profile.json"
        r = _run([str(SCRIPTS / "voice_profile.py"), "init", "--voice", voice, "--register", register, "--from-stylometry", str(sty), "--output", str(prof)])
        if r.returncode != 0 or not prof.exists():
            raise RuntimeError("profile init failed: " + (r.stderr or r.stdout)[-400:])
        profile = json.loads(prof.read_text())
        words = json.loads(sty.read_text())["corpus_stats"]["word_count"]
    return {"profile": profile, "words": words, "warnings": warnings}


def validate_profile(profile: dict) -> bool:
    with tempfile.TemporaryDirectory() as d:
        p = Path(d) / "profile.json"
        p.write_text(json.dumps(profile))
        return _run([str(SCRIPTS / "voice_profile.py"), "validate", str(p)]).returncode == 0


def check_text(profile: dict, text: str, register: str = None) -> dict:
    with tempfile.TemporaryDirectory() as d:
        p = Path(d) / "profile.json"
        p.write_text(json.dumps(profile))
        args = [str(SCRIPTS / "voice_check.py"), "-", "--profile", str(p), "--json"]
        if register:
            args += ["--register", register]
        r = _run(args, input_text=text)
        out = r.stdout
        cut = out.rfind("VOICE_CHECK_")
        out = out[:cut] if cut != -1 else out
        if not out.strip():
            raise RuntimeError("check failed: " + (r.stderr or "no output")[-300:])
        return json.loads(out)

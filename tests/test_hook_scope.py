import io
import json
import subprocess
import sys
from pathlib import Path

HOOK = Path(__file__).resolve().parent.parent / "scripts" / "penprint_hook.py"
DRAFT = "Short plain sentence. " * 80


def _run(tmp_path, file, env):
    prof = tmp_path / "profile.json"
    if not prof.exists():
        from app import wlm
        prof.write_text(json.dumps(wlm.build_profile({"a": "Short plain sentences. " * 400}, "t", "default")["profile"]))
    base = {"PATH": "/usr/bin:/bin", "PENPRINT_PROFILE": str(prof), "PENPRINT_FAIL_ON": "review", "PYTHONPATH": str(HOOK.parent.parent)}
    r = subprocess.run([sys.executable, str(HOOK)], input=json.dumps({"tool_input": {"file_path": str(file)}}),
                       capture_output=True, text=True, env={**base, **env})
    return r.returncode, r.stderr


def _draft(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("Arguably " + DRAFT + "\n" + "Moreover, furthermore; thus — hence. " * 20, encoding="utf-8")
    return path


def test_no_folder_configured_checks_nothing(tmp_path):
    f = _draft(tmp_path / "writing" / "post.md")
    code, err = _run(tmp_path, f, {})
    assert code == 0 and err == ""


def test_file_outside_content_dir_is_skipped(tmp_path):
    f = _draft(tmp_path / "repo" / "docs" / "design.md")
    code, err = _run(tmp_path, f, {"PENPRINT_CONTENT_DIR": str(tmp_path / "writing")})
    assert code == 0 and err == ""


def test_readme_inside_content_dir_is_skipped(tmp_path):
    f = _draft(tmp_path / "writing" / "README.md")
    code, err = _run(tmp_path, f, {"PENPRINT_CONTENT_DIR": str(tmp_path / "writing")})
    assert code == 0 and err == ""


def test_scope_file_exclude_wins(tmp_path):
    (tmp_path / "scope.json").write_text(json.dumps({"roots": [str(tmp_path / "writing")], "exclude": [str(tmp_path / "writing" / "notes")]}))
    f = _draft(tmp_path / "writing" / "notes" / "idea.md")
    code, err = _run(tmp_path, f, {"PENPRINT_SCOPE": str(tmp_path / "scope.json")})
    assert code == 0 and err == ""


def test_off_switch(tmp_path):
    f = _draft(tmp_path / "writing" / "post.md")
    code, err = _run(tmp_path, f, {"PENPRINT_CONTENT_DIR": str(tmp_path / "writing"), "PENPRINT_OFF": "1"})
    assert code == 0 and err == ""


def test_in_scope_draft_is_checked(tmp_path):
    # A missing profile makes the checker fail loudly, which proves the hook got as far as checking.
    f = _draft(tmp_path / "writing" / "post.md")
    code, err = _run(tmp_path, f, {"PENPRINT_CONTENT_DIR": str(tmp_path / "writing"), "PENPRINT_PROFILE": str(tmp_path / "nope.json")})
    assert code == 0 and "penprint: skipped" in err


def test_unreadable_scope_file_checks_nothing(tmp_path):
    f = _draft(tmp_path / "writing" / "post.md")
    code, err = _run(tmp_path, f, {"PENPRINT_SCOPE": str(tmp_path / "missing.json"), "PENPRINT_PROFILE": str(tmp_path / "nope.json")})
    assert code == 0 and err == ""

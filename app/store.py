import json
import os
import re
import uuid
from pathlib import Path

_ID = re.compile(r"[0-9a-f]{32}")


def root() -> Path:
    p = Path(os.environ.get("VE_DATA_DIR", "./data"))
    p.mkdir(parents=True, exist_ok=True)
    return p


def new_id() -> str:
    return uuid.uuid4().hex


def _path(kind: str, id_: str) -> Path:
    if not _ID.fullmatch(id_ or ""):
        raise KeyError(id_)
    d = root() / kind
    d.mkdir(parents=True, exist_ok=True)
    return d / f"{id_}.json"


def save(kind: str, id_: str, obj: dict) -> None:
    p = _path(kind, id_)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False), encoding="utf-8")
    tmp.replace(p)


def load(kind: str, id_: str) -> dict:
    p = _path(kind, id_)
    if not p.exists():
        raise KeyError(id_)
    return json.loads(p.read_text(encoding="utf-8"))


def append_log(pid: str, entry: dict) -> None:
    """Append-only decision log for one profile (one JSON object per line)."""
    if not _ID.fullmatch(pid or ""):
        raise KeyError(pid)
    d = root() / "logs"
    d.mkdir(parents=True, exist_ok=True)
    with open(d / f"{pid}.jsonl", "a", encoding="utf-8") as f:
        f.write(json.dumps(entry, ensure_ascii=False) + "\n")


def read_log(pid: str, limit: int = 200) -> list:
    if not _ID.fullmatch(pid or ""):
        raise KeyError(pid)
    p = root() / "logs" / f"{pid}.jsonl"
    if not p.exists():
        return []
    lines = p.read_text(encoding="utf-8").splitlines()[-limit:]
    return [json.loads(l) for l in lines if l.strip()]

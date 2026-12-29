"""Rule packs: layers of rules applied on top of a profile.

Order of layers, later wins: base pack, then industry pack, then the client's own profile. A pack
adds banned phrases (`extra_phrases`, which block) and advice phrases (`advice_phrases`, reported
as info and never affecting the verdict). The applied pack names and versions are written into
the merged profile, so a profile's hash changes when its packs change.
"""
import copy
import json
import re
from pathlib import Path

DEFAULT_DIR = Path(__file__).resolve().parent.parent / "packs"
_NAME = re.compile(r"[a-z0-9][a-z0-9-]{0,40}")


def load(name: str, packs_dir=None) -> dict:
    if not _NAME.fullmatch(name or ""):
        raise KeyError(name)
    p = Path(packs_dir or DEFAULT_DIR) / f"{name}.json"
    if not p.exists():
        raise KeyError(name)
    return json.loads(p.read_text(encoding="utf-8"))


def available(packs_dir=None) -> list:
    d = Path(packs_dir or DEFAULT_DIR)
    out = []
    for f in sorted(d.glob("*.json")):
        if f.stem == "tells":
            continue
        j = json.loads(f.read_text(encoding="utf-8"))
        out.append({"name": j["name"], "version": j.get("version", "1"), "description": j.get("description", "")})
    return out


def apply(profile: dict, pack_names=None, packs_dir=None) -> dict:
    names = pack_names if pack_names is not None else profile.get("packs") or []
    if not names:
        return profile
    merged = copy.deepcopy(profile)
    bans = merged.setdefault("bans", {})
    extra = list(bans.get("extra_phrases", []))
    advice = []
    clusters = list(merged.get("clusters", []))
    applied = []
    for n in names:
        pk = load(n, packs_dir)
        for ph in pk.get("extra_phrases", []):
            if ph not in extra:
                extra.append(ph)
        for ph in pk.get("advice_phrases", []):
            if ph not in advice:
                advice.append(ph)
        clusters.extend(c for c in pk.get("clusters", []) if c not in clusters)
        applied.append({"name": pk["name"], "version": pk.get("version", "1")})
    bans["extra_phrases"] = extra
    merged["advice_phrases"] = advice
    merged["clusters"] = clusters
    merged["packs_applied"] = applied
    return merged


def advice_hits(text: str, phrases: list) -> list:
    """Info-level hits for advice phrases, with line numbers. Never affects a verdict."""
    if not phrases:
        return []
    out = []
    for i, line in enumerate(text.split("\n"), 1):
        low = line.lower()
        for ph in phrases:
            for m in re.finditer(r"(?<![^\W\d_])" + re.escape(ph.lower()) + r"(?![^\W\d_])", low):
                out.append({"rule": "ADVICE_PHRASE", "severity": "info", "line": i, "excerpt": line[max(0, m.start() - 20):m.end() + 20].strip(),
                            "message": f"'{ph}' is advice only: it marks formal or detached writing, not a rule of this voice.",
                            "span": {"start": None, "end": None, "line": i, "col": m.start() + 1, "precision": "line"}})
    return out


def cluster_hits(text: str, clusters: list) -> list:
    """Review-level hits when a text uses several phrases from one approved list.

    A single phrase proves nothing (each appears in the author's own posts), so a cluster fires only when
    at least `min` distinct phrases are present. Phrases match as stems inside the lower-cased word stream
    ("adapt" matches "adapted"). A cluster can raise a PASS to REVIEW. It never blocks."""
    out = []
    if not clusters:
        return out
    words = " ".join(re.findall(r"[a-z\u2019']+", text.lower().replace("\u2019", "'")))
    for cl in clusters:
        found = [p for p in cl["phrases"] if p.lower() in words]
        if len(found) >= int(cl.get("min", 2)):
            out.append({"rule": "PHRASE_CLUSTER", "severity": "review", "line": 1, "excerpt": ", ".join(found),
                        "message": cl.get("message", "Several phrases from the '" + cl.get("name", "cluster") + "' list appear together."),
                        "span": {"start": None, "end": None, "line": 1, "col": 1, "precision": "line"}})
    return out

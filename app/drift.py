"""Drift report: how a site's published posts compare with a voice profile, month by month.

Incremental: a run fetches only posts modified since the last run (the cursor), scores them with
the same deterministic checker, and keeps small per-post numbers (never the text). A monthly report
adds uncertainty ranges so one noisy month is not read as a trend.
"""
import collections
import math
from datetime import datetime, timezone

from . import checker, cleaning, store

FLAG_RULES = ("EXTRA_PHRASE", "PERFORMATIVE_VERB", "EM_DASH")


def post_text(title: str, html: str, bad: set) -> str:
    lines = [l for l in cleaning.html_to_lines(html) if cleaning.norm(l) not in bad]
    t = cleaning.html_to_lines(title)[:1]
    return "\n\n".join(t + lines)


def record_for(post: dict, res: dict) -> dict:
    return {"id": post["id"], "title": post.get("title", ""), "date": post.get("date", ""), "modified": post.get("modified", ""), "words": res["words"],
            "score": res["score"], "verdict": res["verdict"], "counts": res["counts"],
            "top": sorted({h["rule"] for h in res["hits"] if h["severity"] != "info"})[:5],
            "scored_at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "profile_hash": res["profile_hash"]}


def load_state(pid: str) -> dict:
    try:
        return store.load("drift", pid)
    except KeyError:
        return {"cursor": "", "posts": {}, "runs": []}


def ingest(pid: str, profile: dict, posts: list, bad: set, register: str = None, pack_names=None) -> dict:
    """posts: [{id,title,html,date,modified}]. Scores each and updates the state."""
    st = load_state(pid)
    n = 0
    for p in posts:
        text = post_text(p.get("title", ""), p.get("html", ""), bad)
        if len(text.split()) < 20:
            continue
        res = checker.check(profile, text, register, pack_names=pack_names)
        st["posts"][p["id"]] = record_for(p, res)
        n += 1
        st["cursor"] = max(st["cursor"], p.get("modified", ""))
    st["runs"] = (st["runs"] + [{"at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "scored": n}])[-50:]
    store.save("drift", pid, st)
    return {"scored": n, "total_posts": len(st["posts"]), "cursor": st["cursor"]}


def poisson_ci(count: int, words: int) -> list:
    """Approximate 95% interval for a rate per 1,000 words."""
    if words <= 0:
        return [0.0, 0.0]
    lo = max(0.0, (math.sqrt(count) - 0.98) ** 2)
    hi = (math.sqrt(count + 1) + 0.98) ** 2
    return [round(lo * 1000 / words, 2), round(hi * 1000 / words, 2)]


def wilson(k: int, n: int) -> list:
    if n == 0:
        return [0.0, 0.0]
    z, p = 1.96, k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return [round(max(0, c - h), 3), round(min(1, c + h), 3)]


def report(pid: str, group_by: str = "modified", worst: int = 10) -> dict:
    st = load_state(pid)
    posts = list(st["posts"].values())
    months = collections.defaultdict(list)
    for p in posts:
        key = (p.get(group_by) or p.get("date") or "")[:7]
        if key:
            months[key].append(p)
    rows = []
    for m in sorted(months):
        ps = months[m]
        words = sum(p["words"] for p in ps)
        flags = sum(sum(p["counts"].get(r, 0) for r in FLAG_RULES) for p in ps)
        blocked = sum(1 for p in ps if p["verdict"] == "BLOCK")
        rows.append({"month": m, "posts": len(ps), "words": words,
                     "mean_score": round(sum(p["score"] for p in ps) / len(ps), 1),
                     "flags_per_1000_words": round(flags * 1000 / max(words, 1), 2), "flags_ci95": poisson_ci(flags, words),
                     "em_dash_per_1000_words": round(sum(p["counts"].get("EM_DASH", 0) for p in ps) * 1000 / max(words, 1), 2),
                     "blocked_share": round(blocked / len(ps), 3), "blocked_share_ci95": wilson(blocked, len(ps)),
                     "thin": len(ps) < 5 or words < 2000})
    worst_posts = sorted(posts, key=lambda p: (p["score"], p["id"]))[:worst]
    return {"posts_scored": len(posts), "cursor": st["cursor"], "group_by": group_by, "months": rows,
            "worst_posts": [{k: p[k] for k in ("id", "title", "date", "modified", "score", "verdict", "top")} for p in worst_posts],
            "note": "Rows marked thin have fewer than 5 posts or 2,000 words; do not read a trend from them. Ranges are approximate 95% intervals."}

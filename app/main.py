"""PenPrint: profile builder service.

Flow: create a corpus (from texts or a WordPress site) -> review suggested authorship labels ->
build a profile from the owner's own text -> review proposed rules -> approve -> check drafts.
Nothing the owner has not approved becomes a rule.
"""
import hmac
import os
import random
from datetime import datetime, timezone
from typing import Literal, Optional, Union

from fastapi import Depends, FastAPI, Header, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from . import checker, drift, mcp as mcp_mod, engine, funcwords, cleaning, labels, mining, packs as packs_mod, store, wlm, wp
from .net import BlockedURL

MIN_WORDS = 5000
RELIABLE_WORDS = 20000
MAX_DOCS = 3000
MAX_TEXT = 200_000

app = FastAPI(title="PenPrint", version="0.1.0")


def require_token(authorization: Optional[str] = Header(default=None)):
    token = os.environ.get("VE_API_TOKEN", "")
    if not token:
        if os.environ.get("VE_ALLOW_NO_AUTH") == "1":
            return
        raise HTTPException(503, "VE_API_TOKEN is not set")
    given = (authorization or "").removeprefix("Bearer ").strip()
    if not hmac.compare_digest(given.encode(), token.encode()):
        raise HTTPException(401, "bad or missing bearer token")


class DocIn(BaseModel):
    id: str = Field(min_length=1, max_length=120)
    title: str = ""
    text: str = Field(max_length=MAX_TEXT)
    date: str = ""
    modified: str = ""
    categories: list = []


class TextSource(BaseModel):
    type: Literal["texts"]
    docs: list = Field(max_length=MAX_DOCS)


class WPSource(BaseModel):
    type: Literal["wordpress"]
    base_url: str
    username: str = ""
    app_password: str = ""


class CorpusCfg(BaseModel):
    ai_cutoff: str = "2022-11-30"
    other_author_names: list = []
    exclude_categories: list = []
    min_words: int = 40


class CorpusIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    source: Union[WPSource, TextSource] = Field(discriminator="type")
    config: CorpusCfg = CorpusCfg()


class LabelsIn(BaseModel):
    labels: dict


class ProfileIn(BaseModel):
    model_config = ConfigDict(populate_by_name=True)
    corpus_id: str
    name: str = Field(min_length=1, max_length=80)
    register_name: str = Field(default="default", alias="register")
    use_suggestions: bool = False
    packs: list = []
    register_by_category: dict = {}
    heldout_fraction: float = Field(default=0.12, ge=0, le=0.4)
    seed: int = 7


class RulesIn(BaseModel):
    approve: list = []
    reject: list = []
    approved_by: str = Field(min_length=1, max_length=120)


class CheckIn(BaseModel):
    model_config = ConfigDict(populate_by_name=True)
    text: str = Field(max_length=MAX_TEXT)
    register_name: Optional[str] = Field(default=None, alias="register")
    min_score: Optional[int] = Field(default=None, ge=0, le=100)


class OverrideIn(BaseModel):
    by: str = Field(min_length=1, max_length=120)
    reason: str = Field(min_length=3, max_length=500)


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


@app.get("/healthz")
def healthz():
    return {"ok": True}


@app.post("/v1/corpora", dependencies=[Depends(require_token)])
def create_corpus(body: CorpusIn):
    cfg = body.config.model_dump()
    warnings, raw = [], {}
    if isinstance(body.source, WPSource):
        try:
            got = wp.fetch_posts(body.source.base_url, body.source.username, body.source.app_password)
        except BlockedURL as e:
            raise HTTPException(400, f"URL not allowed: {e}")
        except Exception as e:
            raise HTTPException(502, f"could not read the site: {type(e).__name__}")
        if got["protected_ids"]:
            warnings.append(f"{len(got['protected_ids'])} posts came back protected and were skipped; check the account can read members-only posts.")
        for p in got["posts"]:
            raw[p["id"]] = {"id": p["id"], "title": cleaning.html_to_lines(p["title"])[:1] or [""], "lines": cleaning.html_to_lines(p["html"]),
                            "date": p["date"], "modified": p["modified"], "categories": p["categories"]}
    else:
        for d in body.source.docs:
            d = DocIn(**d) if isinstance(d, dict) else d
            raw[d.id] = {"id": d.id, "title": [d.title], "lines": [l.strip() for l in d.text.split("\n") if l.strip()], "date": d.date, "modified": d.modified, "categories": d.categories}
    if not raw:
        raise HTTPException(422, "no documents")
    if len(raw) > MAX_DOCS:
        raise HTTPException(413, "too many documents")
    bad = cleaning.find_boilerplate({i: r["lines"] for i, r in raw.items()})
    cleaned = cleaning.clean_docs({i: r["lines"] for i, r in raw.items()}, bad)
    docs, counts = {}, {}
    for i, r in raw.items():
        text = "\n\n".join(([r["title"][0]] if r["title"] and r["title"][0] else []) + cleaned[i])
        doc = {"id": i, "title": r["title"][0] if r["title"] else "", "date": r["date"], "modified": r["modified"], "categories": r["categories"], "text": text, "words": len(text.split())}
        doc["suggested_label"], doc["reasons"] = labels.suggest_label(doc, cfg)
        doc["label"] = None
        docs[i] = doc
        counts[doc["suggested_label"]] = counts.get(doc["suggested_label"], 0) + 1
    cid = store.new_id()
    store.save("corpora", cid, {"id": cid, "name": body.name, "created": now(), "config": cfg, "boilerplate_lines_removed": len(bad), "boilerplate": sorted(bad), "docs": docs})
    return {"corpus_id": cid, "documents": len(docs), "words": sum(d["words"] for d in docs.values()), "boilerplate_lines_removed": len(bad), "suggested_labels": counts, "warnings": warnings}


def _corpus(cid: str) -> dict:
    try:
        return store.load("corpora", cid)
    except KeyError:
        raise HTTPException(404, "corpus not found")


@app.get("/v1/corpora/{cid}", dependencies=[Depends(require_token)])
def get_corpus(cid: str):
    c = _corpus(cid)
    return {"corpus_id": cid, "name": c["name"], "boilerplate_lines_removed": c["boilerplate_lines_removed"],
            "docs": [{k: d[k] for k in ("id", "title", "date", "modified", "words", "suggested_label", "reasons", "label")} for d in c["docs"].values()]}


@app.put("/v1/corpora/{cid}/labels", dependencies=[Depends(require_token)])
def set_labels(cid: str, body: LabelsIn):
    c = _corpus(cid)
    bad = {k: v for k, v in body.labels.items() if v not in labels.LABELS or k not in c["docs"]}
    if bad:
        raise HTTPException(422, f"unknown document or label: {list(bad)[:5]}")
    for k, v in body.labels.items():
        c["docs"][k]["label"] = v
    store.save("corpora", cid, c)
    return {"updated": len(body.labels)}


def _verdicts(profile: dict, texts: list, register: str, rng: random.Random, cap: int = 60) -> dict:
    sample = texts if len(texts) <= cap else rng.sample(texts, cap)
    out = {"n": len(sample), "BLOCK": 0, "REVIEW": 0, "PASS": 0}
    prep = engine.prepare(profile)
    for t in sample:
        out[engine.run_raw(prep, t, register)["verdict"]] += 1
    return out


@app.post("/v1/profiles", dependencies=[Depends(require_token)])
def create_profile(body: ProfileIn):
    c = _corpus(body.corpus_id)
    groups = {"hers": [], "not_hers": [], "ai_assisted": []}
    for d in c["docs"].values():
        lab = d["label"] or (d["suggested_label"] if body.use_suggestions else "unknown")
        if lab in groups and d["words"] >= c["config"]["min_words"]:
            groups[lab].append(d)
    for n in body.packs:
        try:
            packs_mod.load(n)
        except KeyError:
            raise HTTPException(422, f"unknown rule pack: {n}")
    words = sum(d["words"] for d in groups["hers"])
    if words < MIN_WORDS:
        raise HTTPException(422, f"need at least {MIN_WORDS} words labelled hers; found {words}. Label more documents or set use_suggestions.")
    rng = random.Random(body.seed)
    hers = sorted(groups["hers"], key=lambda d: d["id"])
    rng.shuffle(hers)
    nh = int(len(hers) * body.heldout_fraction) if len(hers) >= 10 else 0
    held, train = hers[:nh], hers[nh:]
    if sum(d["words"] for d in train) < MIN_WORDS:
        held, train = [], hers
    # A profile learns from text labelled hers and nothing else. AI-assisted text would teach the assistant's voice.
    assert all((d["label"] or d["suggested_label"]) == "hers" for d in train)
    built = wlm.build_profile({d["id"]: d["text"] for d in train}, body.name, body.register_name)
    profile = built["profile"]
    meta = {"registers": {}, "funcwords": funcwords.fit([d["text"] for d in sorted(train, key=lambda d: d["id"])])}
    skipped = {}
    if body.register_by_category:
        by_reg = {}
        for d in train:
            r = next((body.register_by_category[c] for c in d.get("categories", []) if c in body.register_by_category), None)
            if r and r != body.register_name:
                by_reg.setdefault(r, []).append(d)
        for r, ds in sorted(by_reg.items()):
            w = sum(x["words"] for x in ds)
            if w < MIN_WORDS:
                skipped[r] = w
                continue
            sub = wlm.build_profile({x["id"]: x["text"] for x in ds}, body.name, r)["profile"]
            profile["registers"][r] = sub["registers"][r]
            meta["registers"][r] = {"words": w, "docs": len(ds), "reliable": w >= RELIABLE_WORDS}
    meta["registers"].setdefault(body.register_name, {"words": built["words"], "docs": len(train), "reliable": built["words"] >= RELIABLE_WORDS})
    profile["penprint"] = meta
    # Rules come from the difference between her text and AI-assisted text only. Another human
    # author differs in many ways that are not "AI tells", so not_hers is scored but never mined.
    ai_controls = [d["text"] for d in groups["ai_assisted"]]
    candidates = mining.mine([d["text"] for d in train], ai_controls) if ai_controls else []
    reg = body.register_name
    evaluation = {}
    if held:
        evaluation["heldout_hers"] = _verdicts(profile, [d["text"] for d in held], reg, rng)
    for g in ("not_hers", "ai_assisted"):
        if groups[g]:
            evaluation[g] = _verdicts(profile, [d["text"] for d in groups[g]], reg, rng)
    pid = store.new_id()
    rec = {"id": pid, "name": body.name, "register": reg, "created": now(), "corpus_id": body.corpus_id, "train_documents": len(train), "built_from": {"doc_ids": sorted(d["id"] for d in train), "labels": ["hers"], "excluded": {g: len(groups[g]) for g in ("not_hers", "ai_assisted")}}, "words": built["words"],
           "reliable": built["words"] >= RELIABLE_WORDS, "warnings": built["warnings"], "profile": profile, "packs": body.packs, "candidate_rules": candidates,
           "evaluation": evaluation, "approvals": []}
    store.save("profiles", pid, rec)
    return {k: rec[k] for k in ("id", "name", "train_documents", "built_from", "words", "reliable", "warnings", "candidate_rules", "evaluation")} | {"profile_id": pid, "registers": meta["registers"], "skipped_registers": skipped}


def _profile(pid: str) -> dict:
    try:
        return store.load("profiles", pid)
    except KeyError:
        raise HTTPException(404, "profile not found")


@app.get("/v1/profiles/{pid}", dependencies=[Depends(require_token)])
def get_profile(pid: str):
    return _profile(pid)


@app.post("/v1/profiles/{pid}/rules", dependencies=[Depends(require_token)])
def decide_rules(pid: str, body: RulesIn):
    rec = _profile(pid)
    by_id = {r["id"]: r for r in rec["candidate_rules"]}
    unknown = [i for i in body.approve + body.reject if i not in by_id]
    if unknown:
        raise HTTPException(422, f"unknown rule ids: {unknown}")
    prof = rec["profile"]
    for rid in body.approve:
        r = by_id[rid]
        r["status"] = "approved"
        if r["kind"] == "phrase":
            phrases = prof.setdefault("bans", {}).setdefault("extra_phrases", [])
            if r["phrase"] not in phrases:
                phrases.append(r["phrase"])
            prof.setdefault("rule_overrides", {})["EXTRA_PHRASE"] = "review"
        elif r["kind"] == "em_dash":
            prof.setdefault("rule_overrides", {})["EM_DASH"] = "block"
    for rid in body.reject:
        by_id[rid]["status"] = "rejected"
    rec["approvals"].append({"at": now(), "by": body.approved_by, "approved": body.approve, "rejected": body.reject})
    if not wlm.validate_profile(prof):
        raise HTTPException(500, "profile failed validation after applying rules")
    store.save("profiles", pid, rec)
    return {"approved": body.approve, "rejected": body.reject, "profile_valid": True}


@app.get("/v1/packs", dependencies=[Depends(require_token)])
def list_packs():
    return {"packs": packs_mod.available()}


@app.post("/v1/profiles/{pid}/check", dependencies=[Depends(require_token)])
def check(pid: str, body: CheckIn):
    rec = _profile(pid)
    try:
        res = checker.check(rec["profile"], body.text, body.register_name or rec["register"], body.min_score, pack_names=rec.get("packs"))
    except KeyError as e:
        raise HTTPException(422, f"unknown rule pack or register: {e}")
    # The log keeps a fingerprint of the text, never the text.
    cid = store.new_id()
    store.append_log(pid, {"type": "check", "check_id": cid, "at": now(), "text_sha256": res["text_sha256"], "words": res["words"], "verdict": res["verdict"],
                           "score": res["score"], "register": res["register"], "profile_hash": res["profile_hash"], "engine_version": res["engine_version"]})
    return res | {"check_id": cid}


@app.post("/v1/profiles/{pid}/checks/{cid}/override", dependencies=[Depends(require_token)])
def override_check(pid: str, cid: str, body: OverrideIn):
    _profile(pid)
    if not any(e.get("check_id") == cid and e.get("type") == "check" for e in store.read_log(pid, 5000)):
        raise HTTPException(404, "check not found")
    store.append_log(pid, {"type": "override", "check_id": cid, "at": now(), "by": body.by, "reason": body.reason})
    return {"ok": True}


@app.get("/v1/profiles/{pid}/log", dependencies=[Depends(require_token)])
def get_log(pid: str, limit: int = 200):
    _profile(pid)
    return {"entries": store.read_log(pid, max(1, min(limit, 1000)))}


class DriftRunIn(BaseModel):
    source: Union[WPSource, TextSource] = Field(discriminator="type")
    full: bool = False


@app.post("/v1/profiles/{pid}/drift/run", dependencies=[Depends(require_token)])
def drift_run(pid: str, body: DriftRunIn):
    rec = _profile(pid)
    bad = set(_corpus(rec["corpus_id"]).get("boilerplate", []))
    st = drift.load_state(pid)
    if isinstance(body.source, WPSource):
        since = "" if body.full else st["cursor"]
        try:
            got = wp.fetch_posts(body.source.base_url, body.source.username, body.source.app_password, modified_after=since)
        except BlockedURL as e:
            raise HTTPException(400, f"URL not allowed: {e}")
        except Exception as e:
            raise HTTPException(502, f"could not read the site: {type(e).__name__}")
        posts, protected = got["posts"], len(got["protected_ids"])
    else:
        posts = [{"id": d["id"], "title": d.get("title", ""), "html": d["text"], "date": d.get("date", ""), "modified": d.get("modified", "")} for d in body.source.docs]
        protected = 0
    out = drift.ingest(pid, rec["profile"], posts, bad, rec["register"], rec.get("packs"))
    return out | {"protected_skipped": protected}


@app.get("/v1/profiles/{pid}/drift", dependencies=[Depends(require_token)])
def drift_report(pid: str, group_by: Literal["modified", "date"] = "modified"):
    _profile(pid)
    return drift.report(pid, group_by)


class _ServerBackend(mcp_mod.Backend):
    def default_id(self):
        raise HTTPException(422, "profile_id is required")

    def get(self, pid):
        try:
            return store.load("profiles", pid)
        except KeyError:
            return None

    def list(self):
        d = store.root() / "profiles"
        out = []
        for f in sorted(d.glob("*.json")) if d.exists() else []:
            r = store.load("profiles", f.stem)
            out.append({"id": r["id"], "name": r["name"], "words": r["words"], "reliable": r["reliable"]})
        return out

    def log_check(self, pid, res):
        cid = store.new_id()
        store.append_log(pid, {"type": "check", "via": "mcp", "check_id": cid, "at": now(), "text_sha256": res["text_sha256"], "words": res["words"], "verdict": res["verdict"],
                               "score": res["score"], "register": res["register"], "profile_hash": res["profile_hash"], "engine_version": res["engine_version"]})
        return cid

    def drift(self, pid, group_by):
        return drift.report(pid, group_by if group_by in ("modified", "date") else "modified")


@app.post("/mcp", dependencies=[Depends(require_token)])
def mcp_endpoint(message: dict):
    try:
        resp = mcp_mod.handle(message, _ServerBackend())
    except HTTPException as e:
        resp = {"jsonrpc": "2.0", "id": message.get("id"), "error": {"code": -32602, "message": e.detail}}
    if resp is None:
        from fastapi import Response
        return Response(status_code=202)
    return resp

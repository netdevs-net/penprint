"""MCP server (JSON-RPC 2.0) for PenPrint.

Two ways to run it: over HTTP at POST /mcp on the service (bearer token, many profiles), or over
stdio for one local profile file (`python -m app.mcp_stdio --profile profile.json`).

Tools: check_draft, get_profile, list_profiles, drift_report, explain_hit.
There is deliberately NO tool that approves or changes rules. An agent must never approve its own
rules; a person does that through the API.
"""
import json

from . import checker, drift, packs

PROTOCOL = "2025-03-26"

RULE_HELP = {
    "EM_DASH": "An em dash in prose. Replace it with a comma or a period.",
    "EXTRA_PHRASE": "A phrase the profile owner approved as off-voice. Reword it plainly.",
    "PERFORMATIVE_VERB": "A verb that announces effort (delve, foster, leverage). Use the plain verb.",
    "FILLER_OPENER": "A throat-clearing opener. Start with the point.",
    "STANCE_OPENER": "An adverb that announces attitude (honestly, importantly). Delete it.",
    "EMPTY_INTENSIFIER": "An intensifier that adds no fact. Cut it or give the fact.",
    "EVALUATIVE_ADJECTIVE": "A judgment word. Replace it with the detail that earns it.",
    "HEDGE_CONNECTIVE": "A hedge such as 'that said'. State the point directly.",
    "STACCATO_RUN": "Several very short sentences in a row. Join the connected thoughts.",
    "TRICOLON": "Three-item lists read as formula. Keep the items that matter.",
    "COMPRESSED_ANTITHESIS": "A 'not X, but Y' or 'rather than' turn. Say what is true, plainly.",
    "ANNOUNCEMENT_COLON": "A short lead-in ending in a colon. Write the sentence.",
    "SEMICOLON": "A semicolon where this voice uses a period.",
    "EXCLAMATION": "An exclamation mark where this voice is calm.",
    "ADVICE_PHRASE": "Advice only: formal wording. It never changes a verdict.",
}


def _text(obj) -> dict:
    return {"content": [{"type": "text", "text": json.dumps(obj, ensure_ascii=False)}]}


def _err(msg: str) -> dict:
    return {"content": [{"type": "text", "text": msg}], "isError": True}


TOOLS = [
    {"name": "check_draft", "description": "Check a draft against a voice profile. Returns verdict, score, exact hit spans with fixes, and drift with direction. Deterministic: no AI model runs.",
     "inputSchema": {"type": "object", "properties": {"profile_id": {"type": "string"}, "text": {"type": "string"}, "register": {"type": "string"}, "min_score": {"type": "integer", "minimum": 0, "maximum": 100}}, "required": ["text"]},
     "annotations": {"readOnlyHint": True, "destructiveHint": False, "openWorldHint": False}},
    {"name": "get_profile", "description": "Summary of a profile: registers, packs, word counts, approved banned phrases. Read only.",
     "inputSchema": {"type": "object", "properties": {"profile_id": {"type": "string"}}, "required": []}, "annotations": {"readOnlyHint": True, "destructiveHint": False, "openWorldHint": False}},
    {"name": "list_profiles", "description": "List the profiles this server can check against.", "inputSchema": {"type": "object", "properties": {}},
     "annotations": {"readOnlyHint": True, "destructiveHint": False, "openWorldHint": False}},
    {"name": "drift_report", "description": "Monthly drift of a site's posts from the profile, with approximate 95% ranges. Server mode only.",
     "inputSchema": {"type": "object", "properties": {"profile_id": {"type": "string"}, "group_by": {"type": "string", "enum": ["modified", "date"]}}, "required": ["profile_id"]},
     "annotations": {"readOnlyHint": True, "destructiveHint": False, "openWorldHint": False}},
    {"name": "explain_hit", "description": "Explain a rule id from a check result and how to fix it.", "inputSchema": {"type": "object", "properties": {"rule": {"type": "string"}}, "required": ["rule"]},
     "annotations": {"readOnlyHint": True, "destructiveHint": False, "openWorldHint": False}},
]


class Backend:
    """What the tools need. Server mode wraps the store; local mode wraps one profile file."""

    def get(self, pid): raise NotImplementedError
    def list(self): raise NotImplementedError
    def log_check(self, pid, res): pass
    def drift(self, pid, group_by): return None


def call_tool(name: str, args: dict, be: Backend) -> dict:
    try:
        if name == "list_profiles":
            return _text({"profiles": be.list()})
        if name == "explain_hit":
            r = str(args.get("rule", "")).upper()
            return _text({"rule": r, "explanation": RULE_HELP.get(r, "No help text for this rule. The hit's own 'fix' field says what to change.")})
        pid = args.get("profile_id") or be.default_id()
        rec = be.get(pid)
        if rec is None:
            return _err("unknown profile")
        if name == "get_profile":
            prof = rec["profile"]
            return _text({"id": pid, "name": rec.get("name"), "default_register": prof.get("default_register"), "registers": list((prof.get("registers") or {}).keys()),
                          "register_info": (prof.get("penprint") or {}).get("registers", {}), "packs": rec.get("packs", []), "words": rec.get("words"), "reliable": rec.get("reliable"),
                          "approved_banned_phrases": (prof.get("bans") or {}).get("extra_phrases", []), "profile_hash": checker.engine.profile_hash(prof)})
        if name == "check_draft":
            text = args.get("text")
            if not isinstance(text, str) or not text.strip():
                return _err("text is required")
            if len(text) > 200_000:
                return _err("text is too long (200,000 characters at most)")
            res = checker.check(rec["profile"], text, args.get("register") or rec.get("register"), args.get("min_score"), pack_names=rec.get("packs"))
            res["check_id"] = be.log_check(pid, res)
            return _text(res)
        if name == "drift_report":
            out = be.drift(pid, args.get("group_by", "modified"))
            return _text(out) if out is not None else _err("drift reports need the PenPrint service")
        return _err("unknown tool")
    except KeyError as e:
        return _err(f"unknown rule pack or register: {e}")


def handle(msg: dict, be: Backend):
    """Return a JSON-RPC response dict, or None for a notification."""
    mid, method = msg.get("id"), msg.get("method")
    if mid is None:
        return None
    def ok(result): return {"jsonrpc": "2.0", "id": mid, "result": result}
    def bad(code, m): return {"jsonrpc": "2.0", "id": mid, "error": {"code": code, "message": m}}
    if method == "initialize":
        return ok({"protocolVersion": PROTOCOL, "capabilities": {"tools": {"listChanged": False}}, "serverInfo": {"name": "penprint", "version": "0.2.0"},
                   "instructions": "Check drafts against a writing-voice profile. Results are deterministic. Rules are approved by a person, never through this server. Check only prose meant to be published in this voice, when the user asks for a check or the draft is one they asked you to write in it. Never check code, configuration, project documentation (README, CLAUDE.md, design notes), commit messages, chat replies or other people's writing."})
    if method == "ping":
        return ok({})
    if method == "tools/list":
        return ok({"tools": TOOLS})
    if method == "tools/call":
        p = msg.get("params") or {}
        if not isinstance(p.get("arguments", {}), dict):
            return bad(-32602, "arguments must be an object")
        return ok(call_tool(p.get("name", ""), p.get("arguments") or {}, be))
    return bad(-32601, f"method not found: {method}")

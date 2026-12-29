# PenPrint: technical reference

Learns an author's voice from their own writing, proposes rules for the owner to approve, and checks drafts against the approved profile. First used on a 944-post senior-activities website.

## Flow

1. `POST /v1/corpora` with texts, or with a WordPress site and an application password. The service removes site-wide boilerplate (the member wall, footer and widgets repeat across pages and were about 80% of the raw words in the first test site) and suggests who wrote each post.
2. `GET /v1/corpora/{id}` to review the suggestions, then `PUT /v1/corpora/{id}/labels` to set `hers`, `not_hers`, `ai_assisted` or `unknown`.
3. `POST /v1/profiles` builds a profile from the `hers` documents only (at least 5,000 words; 20,000 for a profile marked reliable). It holds out some of the author's documents and scores them, and the labelled `not_hers` and `ai_assisted` documents, with the checker. It also proposes rules from the difference.
4. `POST /v1/profiles/{id}/rules` approves or rejects each proposed rule. Only approved rules change the profile, and each decision is recorded with who and when.
5. `POST /v1/profiles/{id}/check` scores a draft: verdict PASS, REVIEW or BLOCK with the hits.

## Suggested labels

Signals, never decisions: modified after the AI cutoff date on a post dated before it, another author's name in the text, an excluded category, a post dated before 2020 that mentions the pandemic, or too little text.

## Run

```
export VE_API_TOKEN=<long random string>
docker build -t penprint . && docker run -p 8080:8080 -e VE_API_TOKEN -v ve-data:/data penprint
```

Settings: `VE_API_TOKEN` (required; `VE_ALLOW_NO_AUTH=1` for local development only), `VE_DATA_DIR`, `VE_ALLOW_PRIVATE_HOSTS=1` and `VE_ALLOW_HTTP=1` (tests only). Fetching a site refuses private and local addresses by default. The application password is used for the fetch and never stored.

## Sites that gate content

Use an account that can read members-only posts. If the site hides members-only text from the public API (for example with a gating plugin), a post that still comes back protected is skipped and reported in `warnings`.

## Tests

`pytest` (needs `pip install -e .[dev]`). The profile builder runs the vendored write-like-me scripts (MIT, see `third_party/write_like_me/NOTICE.md`) as offline subprocesses.

## Limits

English only. Authorship signals are heuristics. A profile from under 20,000 words is marked not reliable. Checks are voice and style rules, not facts: fidelity to a brief is a separate step.

## Checking drafts (v0.2)

Fast, deterministic, no AI model in the check. A 600-word draft takes about 2 ms and a 1,200-word draft about 3 ms in the service (the first version started a Python process per check and took about 64 ms). All 944 posts of the first test site check in 0.7 seconds.

```bash
penprint check draft.md --profile profile.json --min 85        # exit 0 pass, 1 review, 2 block, 3 error
cat draft.md | penprint check - --profile profile.json --json
```

Results carry a verdict, a 0-100 score, every hit with an exact character span and a fix, and drift with a direction and distance. The wording never claims who or what wrote a text. Under 100 words the result is advisory; under 30 words only phrase and sentence rules run.

- **Profiles** learn only from text labelled hers. AI-assisted and unlabelled text is refused. `built_from` records which posts were used.
- **Registers:** `register_by_category` builds a separate register per category. Under 20,000 words a register is marked provisional; an unknown register falls back to the default with a note.
- **Rule packs:** `packs/*.json` add banned phrases and advice-only phrases in layers (`base`, `senior-care`, then the profile). A pack can also list `clusters`: a cluster fires when at least `min` of its phrases appear in one text, and it can raise PASS to REVIEW but never blocks. `packs/tells.json` is a list of suggestions for rule review; nothing in it blocks anything until a person approves it.
- **Function-word style distance** is reported only; it never changes a verdict. The normal range is measured at 150, 250 and 400 words from the author's own text, and a draft is compared with the range for its length. On the first test site it flags about 70% of another writer's posts against 18% of her held-out posts (separation 0.84, where 0.5 is chance). It does **not** separate AI-assisted refreshes of her posts from her own (0.34), because those keep her function-word habits; the phrase and em-dash rules catch those. Read it as "a different writer", not "AI".
- **Decision log:** every check is logged with a fingerprint of the text (never the text), the verdict, score, profile hash and engine version. `POST /v1/profiles/{id}/checks/{check_id}/override` records who overrode a result and why.
- **Drift report:** `POST /v1/profiles/{id}/drift/run` scores only posts modified since the last run; `GET /v1/profiles/{id}/drift` returns a monthly report with approximate 95% ranges and the worst posts.
- **MCP:** `POST /mcp` (bearer token) or `python -m app.mcp_stdio --profile profile.json`. Tools: `check_draft`, `get_profile`, `list_profiles`, `drift_report`, `explain_hit`. There is no tool that approves rules.
- **Claude Code hook:** `scripts/penprint_hook.py` checks a saved `.md`/`.txt` and sends exact hits back to the agent. It is opt-in by folder: it runs only inside `PENPRINT_CONTENT_DIR` or the `roots` of a `PENPRINT_SCOPE` file, and does nothing when neither is set. Inside those folders it still skips README, CLAUDE.md and similar files. `PENPRINT_OFF=1` turns it off for a session. `examples/loop.sh` is a write, check, fix loop.

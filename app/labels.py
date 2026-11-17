"""Suggest who wrote a document, using signals the site itself gives. Suggestions only: the owner decides.

LABELS: hers (the author's own voice), not_hers (another writer), ai_assisted (rewritten or AI-written),
unknown (not yet decided).
"""
import re

LABELS = ("hers", "not_hers", "ai_assisted", "unknown")
ANACHRONISM = re.compile(r"\b(pandemic|covid|coronavirus|self-isolation|lockdown|chatgpt)\b", re.I)


def suggest_label(doc: dict, cfg: dict) -> tuple:
    """doc: id, date (YYYY-MM-DD), modified (YYYY-MM-DD or ''), text, categories (list of str).
    cfg: ai_cutoff (date), other_author_names (list), exclude_categories (list), min_words (int)."""
    reasons = []
    cutoff = cfg.get("ai_cutoff", "2022-11-30")
    text = doc.get("text", "")
    modified = doc.get("modified") or doc.get("date") or ""
    if doc.get("date") and modified and doc["date"] <= cutoff < modified:
        reasons.append("modified_after_cutoff")
    for name in cfg.get("other_author_names", []):
        if re.search(r"\b" + re.escape(name) + r"\b", text, re.I):
            reasons.append("other_author:" + name)
    if set(c.lower() for c in doc.get("categories", [])) & set(c.lower() for c in cfg.get("exclude_categories", [])):
        reasons.append("excluded_category")
    if doc.get("date") and doc["date"] <= cutoff and ANACHRONISM.search(text):
        reasons.append("anachronism_for_date")
    if len(text.split()) < cfg.get("min_words", 40):
        reasons.append("thin_text")
    if any(r.startswith("other_author") or r == "excluded_category" for r in reasons):
        return "not_hers", reasons
    if "modified_after_cutoff" in reasons or "anachronism_for_date" in reasons:
        return "ai_assisted", reasons
    if "thin_text" in reasons:
        return "unknown", reasons
    if doc.get("date") and doc["date"] > cutoff:
        # After the AI cutoff authorship can no longer be assumed; the owner has to say.
        return "unknown", reasons + ["dated_after_cutoff"]
    return "hers", reasons

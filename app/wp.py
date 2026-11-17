"""Fetch posts from a WordPress REST API with an application password.

With the MP REST Gate plugin on the site, a logged-in service account sees members-only text and an
anonymous request does not. A post that comes back marked protected is reported, never used.
"""
import httpx

from .net import check_url


def _strings(v):
    """Text values inside an ACF block, if the site exposes ACF fields in the API."""
    if isinstance(v, str):
        return [v] if len(v.split()) >= 3 else []
    if isinstance(v, dict):
        return [t for x in v.values() for t in _strings(x)]
    if isinstance(v, list):
        return [t for x in v for t in _strings(x)]
    return []

FIELDS = "id,date,modified,slug,link,title,content,categories,status,acf"


def fetch_posts(base_url: str, username: str = "", app_password: str = "", per_page: int = 100, max_pages: int = 60, client: httpx.Client = None, modified_after: str = "") -> dict:
    base = check_url(base_url.rstrip("/"))
    own = client is None
    client = client or httpx.Client(timeout=40, follow_redirects=False)
    posts, protected, categories = [], [], {}
    auth = (username, app_password) if username else None  # public sites need no credentials
    try:
        for page in range(1, max_pages + 1):
            params = {"per_page": per_page, "page": page, "_fields": FIELDS}
            if modified_after:
                params["modified_after"] = modified_after + "T00:00:00"
            r = client.get(base + "/wp-json/wp/v2/posts", params=params, auth=auth)
            if r.status_code == 400 and page > 1:
                break  # past the last page
            r.raise_for_status()
            batch = r.json()
            if not batch:
                break
            for p in batch:
                content = p.get("content", {})
                if content.get("protected") or p.get("mp_gated"):
                    protected.append(p["id"])
                    continue
                posts.append({"id": str(p["id"]), "date": (p.get("date") or "")[:10], "modified": (p.get("modified") or "")[:10], "slug": p.get("slug", ""),
                              "title": (p.get("title") or {}).get("rendered", ""), "html": content.get("rendered", "") + "".join(f"<p>{t}</p>" for t in _strings(p.get("acf"))), "category_ids": p.get("categories", [])})
            if len(batch) < per_page:
                break
        r = client.get(base + "/wp-json/wp/v2/categories", params={"per_page": 100, "_fields": "id,slug"}, auth=auth)
        if r.status_code == 200:
            categories = {c["id"]: c["slug"] for c in r.json()}
    finally:
        if own:
            client.close()
    for p in posts:
        p["categories"] = [categories.get(i, str(i)) for i in p.pop("category_ids")]
    return {"posts": posts, "protected_ids": protected}

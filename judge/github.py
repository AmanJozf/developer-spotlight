"""Fetch what gets judged: profile README, display name, bio and avatar.

One GraphQL request covers a whole batch of developers, which is what lets the
hourly run handle thousands of profiles inside the Actions token's rate limit.
"""
import json
import re
import urllib.request

LOGIN_RE = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,38})$")
BATCH = 40
AVATAR_MIMES = {"image/png", "image/jpeg", "image/webp"}
AVATAR_MAX_BYTES = 2_000_000


def _query(logins):
    blob = "{ ... on Blob { text oid } }"
    users = []
    for i, login in enumerate(logins):
        name = json.dumps(login)
        users.append(
            f"u{i}: user(login: {name}) {{ login databaseId name bio company location websiteUrl avatarUrl(size: 256) "
            f"status {{ emoji message }} "
            f"repository(name: {name}) {{ isPrivate "
            f'a: object(expression: "HEAD:README.md") {blob} '
            f'b: object(expression: "HEAD:readme.md") {blob} }} }}')
    return "query {\n" + "\n".join(users) + "\n}"


def fetch_profiles(logins, token):
    """Return {login: profile}. Logins that no longer exist are left out."""
    out = {}
    logins = [l for l in logins if LOGIN_RE.match(l)]
    for start in range(0, len(logins), BATCH):
        chunk = logins[start:start + BATCH]
        req = urllib.request.Request(
            "https://api.github.com/graphql",
            data=json.dumps({"query": _query(chunk)}).encode(),
            headers={"Authorization": f"bearer {token}", "Content-Type": "application/json",
                     "User-Agent": "developer-spotlight"},
        )
        with urllib.request.urlopen(req, timeout=60) as resp:
            payload = json.load(resp)
        data = payload.get("data")
        if data is None:  # missing users come back as nulls inside data, not as this
            raise RuntimeError(f"GitHub GraphQL failed: {json.dumps(payload.get('errors'))[:300]}")
        for i, login in enumerate(chunk):
            user = data.get(f"u{i}")
            if not user:
                continue
            repo = user.get("repository") or {}
            blob = None if repo.get("isPrivate") else (repo.get("a") or repo.get("b"))
            out[login] = {
                "login": login,
                "id": user.get("databaseId"),
                "name": user.get("name"),
                "bio": user.get("bio"),
                "company": user.get("company"),
                "location": user.get("location"),
                "website": user.get("websiteUrl") or None,
                "status": " ".join(filter(None, [(user.get("status") or {}).get("emoji"), (user.get("status") or {}).get("message")])) or None,
                "readme": (blob or {}).get("text"),
                "readme_sha": (blob or {}).get("oid"),
                "avatar_url": user.get("avatarUrl"),
            }
    return out


def fetch_avatar(url):
    """Return (mime, bytes), or None when the image is missing or unusable."""
    if not url or not url.startswith("https://avatars.githubusercontent.com/"):
        return None
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "developer-spotlight"})
        with urllib.request.urlopen(req, timeout=30) as resp:
            mime = (resp.headers.get("Content-Type") or "").split(";")[0].strip()
            raw = resp.read(AVATAR_MAX_BYTES + 1)
    except OSError:
        return None
    if mime not in AVATAR_MIMES or len(raw) > AVATAR_MAX_BYTES:
        return None
    return mime, raw


def fetch_achievements(login):
    """Names of the achievement badges shown on the profile page, or None when unavailable.
    GitHub's API does not expose them, so this reads the public page. Best effort."""
    try:
        req = urllib.request.Request(f"https://github.com/{login}",
                                     headers={"User-Agent": "Mozilla/5.0 developer-spotlight"})
        with urllib.request.urlopen(req, timeout=20) as resp:
            page = resp.read(600_000).decode("utf-8", "replace")
    except OSError:
        return None
    start = page.find("Achievements</a></h2>")
    if start < 0:
        return []
    end = page.find("<h2", start + 10)
    region = page[start:end if end > 0 else start + 8000]
    names = []
    for name in re.findall(r'alt="Achievement: ([^"]{1,40})"', region):
        if name not in names:
            names.append(name)
    return names


def mock_profiles(logins, token=None):
    return {l: {"login": l, "id": None, "name": l.title(), "bio": "Mock bio.",
                "readme": f"# Hi, I'm {l}\nMock README.", "readme_sha": None, "avatar_url": None}
            for l in logins if LOGIN_RE.match(l)}

"""Live view of a profile README, so animations play on the profile page.

GitHub renders the README to HTML for us (its own markdown API). We wrap that HTML in a locked-down page:
no scripts (a Content-Security-Policy and a sandboxed iframe on the site), images only, so animated GIFs and
SVGs play and nothing else can run. Taken for the same developers as the screenshots, re-done when the README changes.
"""
import json
import re
import urllib.error
import urllib.request
from pathlib import Path

from .pipeline import read_json, write_json

MAX_README_BYTES = 200_000
# Signs that a README animates: GIFs, typing banners, snake graphs, animated SVG generators.
ANIMATED = re.compile(r"\.gif\b|typing-svg|readme-typing|animation=|[?&]animated|github-snake|snk\b|"
                      r"capsule-render[^)\"']*animation|\.apng\b|marquee", re.I)

CSS = """
body{margin:0;padding:28px 36px 40px;background:#0d1117;color:#e6edf3;font:15px/1.6 -apple-system,"Segoe UI",Helvetica,Arial,sans-serif;word-wrap:break-word}
a{color:#4493f8}img,video{max-width:100%}h1,h2{border-bottom:1px solid #3d444d;padding-bottom:.3em}
h1,h2,h3,h4{margin:1.2em 0 .6em}table{border-collapse:collapse;display:block;overflow:auto}
td,th{border:1px solid #3d444d;padding:6px 13px}pre{background:#151b23;padding:14px;overflow:auto;border-radius:6px}
code{background:#656c7633;padding:.15em .35em;border-radius:6px;font-size:90%}pre code{background:none;padding:0}
blockquote{margin:0;padding:0 1em;color:#9198a1;border-left:.25em solid #3d444d}hr{border:0;border-top:1px solid #3d444d}
img[src$="#gh-light-mode-only"],a:has(>img[src$="#gh-light-mode-only"]),source[media*="light"]{display:none!important}
img,video,svg,iframe{height:auto}pre,code{max-width:100%}*{box-sizing:border-box}
@media(max-width:700px){body{padding:16px 14px 28px;font-size:14px}h1{font-size:1.6em}h2{font-size:1.3em}
table,td,th{max-width:100%}td,th{padding:4px 8px}[width]{max-width:100%}}
"""


def restyle(page):
    """Put the current stylesheet into a page rendered earlier, so style fixes need no re-render."""
    page = re.sub(r"<style>.*?</style>", lambda m: f"<style>{CSS}</style>", page, count=1, flags=re.S)
    # With a <base> in place "#section" would leave the page; in-page jumps are not worth that.
    return re.sub(r'(<a\b[^>]*?)\bhref="#[^"]*"', r"\1", page)


def live_path(data, login):
    return Path(data) / "render" / login[:2] / f"{login}.html"


def wrap(html, login):
    csp = "default-src 'none'; img-src https: data:; style-src 'unsafe-inline'"
    return (f'<!doctype html><html><head><meta charset="utf-8"><meta http-equiv="Content-Security-Policy" content="{csp}">'
            f'<meta name="viewport" content="width=device-width,initial-scale=1">'
            f'<base href="https://raw.githubusercontent.com/{login}/{login}/HEAD/" target="_blank">'
            f"<style>{CSS}</style></head><body>{html}</body></html>")


def _api(url, token, data=None, accept="application/vnd.github+json"):
    req = urllib.request.Request(url, data=data, headers={
        "Authorization": f"Bearer {token}", "Accept": accept, "User-Agent": "developer-spotlight",
        "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as resp:
        return resp.read(MAX_README_BYTES * 4)


def render_one(login, token):
    raw = _api(f"https://api.github.com/repos/{login}/{login}/readme", token, accept="application/vnd.github.raw")
    text = raw[:MAX_README_BYTES].decode("utf-8", "replace")
    html = _api("https://api.github.com/markdown", token,
                json.dumps({"text": text, "mode": "gfm", "context": f"{login}/{login}"}).encode(),
                accept="text/html").decode("utf-8", "replace")
    return wrap(html, login), bool(ANIMATED.search(text))


def capture(data, targets, token, limit=30, fetch=render_one):
    """targets: ordered {login: readme_sha}. Renders what is missing or changed. Returns how many were done."""
    data = Path(data)
    index = read_json(data / "render" / "index.json", {})
    todo = [(l, s) for l, s in targets.items() if s and (index.get(l) or {}).get("sha") != s][:limit]
    done = 0
    for login, sha in todo:
        try:
            page, animated = fetch(login, token)
        except (urllib.error.URLError, OSError, ValueError) as e:
            print(f"  live view {login}: {str(e)[:100]}")
            continue
        path = live_path(data, login)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(page, encoding="utf-8")
        index[login] = {"sha": sha, "a": animated}
        done += 1
    if done:
        write_json(data / "render" / "index.json", index)
    print(f"{done} live views rendered")
    return done

"""Round avatars for the README. GitHub strips CSS from READMEs, so the only way to
show a circle is an image that is already a circle: a tiny SVG with the avatar
embedded. Built only for the few hundred developers the README shows, and cached.
"""
import base64
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

SIZE = 64
MAX_AGE = 3 * 24 * 3600
PALETTE = ["#7c3aed", "#ec4899", "#0ea5e9", "#10b981", "#f59e0b", "#ef4444"]


def svg_for(login, jpeg):
    if jpeg:
        mime = "image/png" if jpeg[:4] == b"\x89PNG" else "image/jpeg"
        inner = f'<image href="data:{mime};base64,{base64.b64encode(jpeg).decode()}" width="{SIZE}" height="{SIZE}" clip-path="url(#c)"/>'
    else:  # offline or failed: a coloured circle with the initial
        color = PALETTE[sum(map(ord, login)) % len(PALETTE)]
        inner = (f'<circle cx="32" cy="32" r="32" fill="{color}"/>'
                 f'<text x="32" y="42" font-family="Segoe UI,Arial,sans-serif" font-size="30" font-weight="bold" '
                 f'fill="#fff" text-anchor="middle">{login[:1].upper()}</text>')
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{SIZE}" height="{SIZE}" viewBox="0 0 {SIZE} {SIZE}">'
            f'<defs><clipPath id="c"><circle cx="32" cy="32" r="32"/></clipPath></defs>{inner}</svg>')


def _fetch(login, cache):
    path = cache / f"{login}.img"
    if path.exists() and time.time() - path.stat().st_mtime < MAX_AGE:
        return path.read_bytes()
    try:
        req = urllib.request.Request(f"https://github.com/{login}.png?size={SIZE}",
                                     headers={"User-Agent": "developer-spotlight"})
        with urllib.request.urlopen(req, timeout=20) as resp:
            raw = resp.read(200_000)
        if raw[:2] == b"\xff\xd8" or raw[:4] == b"\x89PNG":
            path.write_bytes(raw)
            return raw
    except OSError:
        pass
    return path.read_bytes() if path.exists() else None


def write(out_dir, logins, cache_dir, offline=False):
    out_dir, cache = Path(out_dir), Path(cache_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    cache.mkdir(parents=True, exist_ok=True)
    logins = sorted(logins)
    if offline:
        images = [None] * len(logins)
    else:
        with ThreadPoolExecutor(max_workers=16) as pool:
            images = list(pool.map(lambda l: _fetch(l, cache), logins))
    for login, img in zip(logins, images):
        (out_dir / f"{login}.svg").write_text(svg_for(login, img), encoding="utf-8")

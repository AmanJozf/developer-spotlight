"""Screenshots of the profile README, taken only for the few developers featured
on the front page. Uses the Chrome that GitHub's Ubuntu runners already have.
Skipped quietly when Playwright is not installed.
"""
import os
from pathlib import Path

from .pipeline import read_json, write_json

WIDTH, THUMB_HEIGHT, FULL_HEIGHT = 760, 440, 1800
VERSION = ":2"  # bump to retake every screenshot



def shot_path(data, login, full=False):
    return Path(data) / "shots" / login[:2] / (f"{login}-full.jpg" if full else f"{login}.jpg")


def capture(data, targets, limit=10):
    """targets: {login: readme_sha}. Re-shoots only when the README changed."""
    data = Path(data)
    index = read_json(data / "shots" / "index.json", {})
    todo = [(l, s) for l, s in targets.items() if s and index.get(l) != s + VERSION][:limit]
    if not todo:
        return 0
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        print("playwright not installed: no screenshots this run")
        return 0
    done = 0
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel=os.environ.get("BROWSER_CHANNEL") or "chrome")
        ctx = browser.new_context(viewport={"width": 1280, "height": 1600}, color_scheme="dark")
        for login, sha in todo:
            page = ctx.new_page()
            try:
                page.goto(f"https://github.com/{login}", wait_until="domcontentloaded", timeout=30000)
                page.wait_for_function("!!document.querySelector('article.markdown-body')", timeout=10000)
                try:
                    page.wait_for_load_state("networkidle", timeout=8000)
                except Exception:
                    pass
                page.evaluate("window.scrollTo(0, 0)")
                page.wait_for_timeout(300)
                box = page.evaluate("""() => {
                    const r = (document.querySelector('#readme') || document.querySelector('article.markdown-body')).getBoundingClientRect();
                    return {x: r.x, y: r.y + window.scrollY, width: r.width, height: r.height};
                }""")
                if box["width"] < 100 or box["height"] < 20:
                    continue
                shot_path(data, login).parent.mkdir(parents=True, exist_ok=True)
                for full, cap in ((True, FULL_HEIGHT), (False, THUMB_HEIGHT)):
                    page.screenshot(path=str(shot_path(data, login, full)), type="jpeg", quality=72, full_page=True,
                                    clip={"x": box["x"], "y": box["y"], "width": min(box["width"], WIDTH),
                                          "height": min(box["height"], cap)})
                index[login] = sha + VERSION
                done += 1
            except Exception as e:
                print(f"  screenshot {login}: {str(e)[:120]}")
            finally:
                page.close()
        browser.close()
    write_json(data / "shots" / "index.json", index)
    print(f"{done} screenshots taken")
    return done

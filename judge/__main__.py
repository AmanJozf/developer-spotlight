"""python -m judge run [--mock]"""
import argparse
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

from . import MODEL, ROOT
from . import avatars, notify, pipeline, render, shots
from .ai import Gemini, Mock
from .github import fetch_profiles, mock_profiles


def main():
    ap = argparse.ArgumentParser(prog="judge")
    ap.add_argument("command", choices=["run", "render"])
    ap.add_argument("--data", default=str(ROOT / "data"))
    ap.add_argument("--site", default=str(ROOT / "_site"))
    ap.add_argument("--mock", action="store_true", help="fake AI and fake profiles, for local testing")
    args = ap.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")

    now = datetime.now(timezone.utc)
    date = now.strftime("%Y-%m-%d")
    if args.command == "run":
        key, token = os.environ.get("GEMINI_API_KEY"), os.environ.get("GITHUB_TOKEN")
        if args.mock:
            ai, fetch = Mock(), mock_profiles
        elif key and token:
            ai, fetch = Gemini(key, MODEL), fetch_profiles
        else:
            ai, fetch = None, None
            print("GEMINI_API_KEY or GITHUB_TOKEN is not set: nothing will be judged, pages are still built.")
        pipeline.run(args.data, ROOT, ROOT / "profiles", ai, fetch, token=token, now=now, mock=args.mock)
    if args.command == "run" and not args.mock:
        try:
            notify.notify_yesterday(args.data, token)
        except Exception as e:  # a failed notification must never block judging
            print(f"notification failed: {e}")
        index, days, _ = render.load(args.data)
        active = pipeline.read_json(Path(args.data) / "active.json", {})
        last = render.latest_verdicts(days)
        joined = render.recent_joins(index, 8)
        wanted = (joined + [r["login"] for r in render.top_n(days.get(date, []), 10)]
                  + [r["login"] for r in render.featured(days.get(date, []), date, 6, exclude=set(joined))])
        wanted = list(dict.fromkeys(wanted))  # newest joins first, no duplicates
        shots.capture(args.data, {l: last[l][0].get("readme_sha") for l in wanted if l in last}, limit=24)
    text, used = render.build_readme(args.data, date)
    (ROOT / "README.md").write_text(text, encoding="utf-8", newline="\n")
    render.site(args.data, args.site, date)
    avatars.write(Path(args.site) / "avatar", used, ROOT / ".avatar-cache", offline=args.mock)
    print(f"README.md and {Path(args.site).name}/ written")


if __name__ == "__main__":
    main()

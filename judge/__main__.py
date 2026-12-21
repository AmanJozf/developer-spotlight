"""python -m judge run [--mock]"""
import argparse
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

from . import MODEL, ROOT
from . import notify, pipeline, render, shots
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
        picks = render.featured(days.get(date, []), date, 10)
        shots.capture(args.data, {r["login"]: r.get("readme_sha") for r in picks})
    (ROOT / "README.md").write_text(render.readme(args.data, date), encoding="utf-8", newline="\n")
    render.site(args.data, args.site, date)
    print(f"README.md and {Path(args.site).name}/ written")


if __name__ == "__main__":
    main()

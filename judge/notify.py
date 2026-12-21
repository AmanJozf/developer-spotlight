"""Tell each day's top 10 about it, once, through GitHub itself.

An issue that @mentions a user makes GitHub notify them. One issue per finished
day, opened early the next UTC day, when the ranking can no longer change.
`notified/DATE.json` on the data branch makes this idempotent.
"""
import json
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

from . import ACTIVE_DAYS, REPO, REPO_URL, SITE
from .pipeline import read_day, read_json, write_json
from .render import MEDALS, mdesc, ranks_for, top_n


def body(date, top, total):
    names = " ".join(f"@{r['login']}" for r in top)
    rows = ["| # | Developer | Award | Score |", "|---|---|---|---|"]
    for i, r in enumerate(top, 1):
        rows.append(f"| {MEDALS.get(i, i)} | [@{r['login']}]({SITE}/u/?u={r['login']}) | {mdesc(r['emoji'])} {mdesc(r['title'])} | **{r['overall']}** |")
    snippets = []
    for r in top:
        l = r["login"]
        snippets.append(f"<details><summary>@{l}</summary>\n\n```markdown\n"
                        f"[![Developer Spotlight]({SITE}/badge/{l}.svg)]({SITE}/u/?u={l})\n```\n\n</details>")
    return (f"Congratulations {names}!\n\n"
            f"You ranked in the **top 10 of {total} developers** judged on {date}. "
            f"The judging categories change every day, so ranks only compare within one day.\n\n"
            + "\n".join(rows) +
            f"\n\n## Show it on your profile\n\nOpen your name below and paste the line into your profile README. "
            f"The badge shows your award, score and rank, and updates by itself.\n\n"
            + "\n".join(snippets) +
            f"\n\n---\n_Verdicts are AI-written entertainment about a README, not statements of fact about a person. "
            f"You are judged once a day for {ACTIVE_DAYS} days after you join. "
            f"Do not want to be listed? Delete your file in `profiles/` with a pull request and your verdicts disappear._")


def create_issue(token, title, text):
    req = urllib.request.Request(
        f"https://api.github.com/repos/{REPO}/issues",
        data=json.dumps({"title": title, "body": text}).encode(),
        headers={"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json",
                 "User-Agent": "developer-spotlight"})
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.load(resp)


def notify_yesterday(data, token, now=None, create=create_issue):
    """Returns the issue number, or None when there was nothing to do."""
    data = Path(data)
    now = now or datetime.now(timezone.utc)
    date = (now - timedelta(days=1)).strftime("%Y-%m-%d")
    marker = data / "notified" / f"{date}.json"
    if marker.exists() or not (data / "days" / f"{date}.jsonl").exists():
        return None
    index = read_json(data / "index.json", {})
    recs = [r for r in read_day(data, date).values() if r["login"] in index]
    top = top_n(recs, 10)
    if not top:
        return None
    total = len(ranks_for({date: recs})[date])
    issue = create(token, f"🏅 Top 10 of {date}", body(date, top, total))
    write_json(marker, {"date": date, "issue": issue.get("number"), "logins": [r["login"] for r in top]}, indent=1)
    print(f"opened issue #{issue.get('number')} for the top 10 of {date}")
    return issue.get("number")

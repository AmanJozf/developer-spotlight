"""The Developer Arrival Feed: one permanent GitHub Discussion, one short comment each time someone is
evaluated. The first one is a welcome with a real @mention. Invited (seeded) developers get no comment, because nobody asked them.

`feed.json` on the data branch remembers what was posted, so a re-run never posts twice. The first run catches up
on everyone already there, a few dozen comments per run.
"""
import json
import time
import urllib.request
from pathlib import Path

from . import ACTIVE_DAYS, NAME, OWNER, SITE
from .pipeline import read_day, read_json, write_json
from datetime import datetime, timezone

from .render import MEDALS, mdesc, top_n

TITLE = "🎉 Developer Arrival Feed"
PER_RUN = 40       # GitHub rate-limits comment creation; the rest waits for the next run
PAUSE = 1.5

INTRO = f"""## 🎉 Developer Arrival Feed

Every developer who joins **Developer Spotlight** gets a welcome here, and every verdict the AI hands out gets
a line. Scroll it to see who just arrived and what the judge said about them.

**Want to be in it?** Add one tiny file to the repo, it takes a minute: see [how to join]({SITE}/).
You are judged once a day for {ACTIVE_DAYS} days. Today's board: [{SITE}/]({SITE}/).

_Verdicts are AI-written entertainment about a README, never statements of fact about a person._"""


def gql(token, query, variables=None):
    req = urllib.request.Request("https://api.github.com/graphql",
                                 data=json.dumps({"query": query, "variables": variables or {}}).encode(),
                                 headers={"Authorization": f"Bearer {token}", "User-Agent": "developer-spotlight"})
    with urllib.request.urlopen(req, timeout=30) as resp:
        out = json.load(resp)
    if out.get("errors"):
        raise RuntimeError(out["errors"][0].get("message", "graphql error"))
    return out["data"]


def find_or_create_discussion(token):
    data = gql(token, "query($o:String!,$n:String!){repository(owner:$o,name:$n){id hasDiscussionsEnabled "
                      "discussions(first:50,orderBy:{field:CREATED_AT,direction:ASC}){nodes{id title}} "
                      "discussionCategories(first:20){nodes{id name}}}}", {"o": OWNER, "n": NAME})["repository"]
    if not data["hasDiscussionsEnabled"]:
        raise RuntimeError("Discussions are not enabled on this repository")
    for d in data["discussions"]["nodes"]:
        if d["title"] == TITLE:
            return d["id"]
    cats = {c["name"]: c["id"] for c in data["discussionCategories"]["nodes"]}
    cat = cats.get("Announcements") or cats.get("General") or next(iter(cats.values()))
    made = gql(token, "mutation($r:ID!,$c:ID!,$t:String!,$b:String!){createDiscussion(input:{repositoryId:$r,categoryId:$c,"
                      "title:$t,body:$b}){discussion{id}}}", {"r": data["id"], "c": cat, "t": TITLE, "b": INTRO})
    return made["createDiscussion"]["discussion"]["id"]


def post_comment(token, discussion, text):
    gql(token, "mutation($d:ID!,$b:String!){addDiscussionComment(input:{discussionId:$d,body:$b}){comment{id}}}",
        {"d": discussion, "b": text})


def verdict(rec, date, rank=None, first=False):
    login = rec["login"]
    best = max(rec.get("scores") or [{"s": 0, "f": "", "e": ""}], key=lambda s: s["s"])
    line = mdesc(rec.get("verdict") or "")
    if len(line) > 150:
        line = line[:147].rsplit(" ", 1)[0] + "…"
    badge = ""
    if rank and rank <= 10:
        badge = (f"\n\n**{MEDALS.get(rank, '🏅')} Top {rank} today, well done!** Show it off: paste this into your profile README\n"
                 f"```markdown\n[![Developer Spotlight]({SITE}/badge/{login}.svg)]({SITE}/u/?u={login})\n```")
    who = f"@{login}" if first else f"[@{login}]({SITE}/u/?u={login})"  # a real mention only on the first verdict
    hello = (f"🎉 **Welcome to the arena!** Your first verdict is in. You will be judged once a day for {ACTIVE_DAYS} days.\n\n"
             if first else "")
    return (f"### {mdesc(rec['emoji'])} {mdesc(rec['title'])}\n"
            f"{hello}{who} · **{rec['overall']}**/100 · best at {mdesc(best['e'])} "
            f"{mdesc(best['f'])} ({best['s']})\n\n"
            f"> _{line}_\n\n"
            f"[Full verdict]({SITE}/u/?u={login}) · [All of {date}]({SITE}/days/{date}.html)" + badge)


def sync(data, index, date, token, poster=post_comment, discussion=None, pause=PAUSE):
    """Post what is new. Returns how many comments were posted."""
    path = Path(data) / "feed.json"
    state = read_json(path, None)
    day = read_day(data, date)
    keys_now = {f"eval:{l}:{date}": l for l, r in day.items()
                if not r.get("declined") and not (index.get(l) or {}).get("seed")}
    done = (state or {}).get("done", {})
    todo = [(k, l) for k, l in keys_now.items() if k not in done]
    def joined(l):
        try:
            t = datetime.fromisoformat(index.get(l, {}).get("j") or "")
            return t if t.tzinfo else t.replace(tzinfo=timezone.utc)
        except ValueError:
            return datetime.max.replace(tzinfo=timezone.utc)
    todo.sort(key=lambda kl: joined(kl[1]))  # oldest member first
    ranks = {r["login"]: i for i, r in enumerate(top_n(list(day.values()), 10), 1)}
    if not todo:
        return 0
    discussion = discussion or find_or_create_discussion(token)
    posted = 0
    for key, login in todo[:PER_RUN]:
        first = f"join:{login}" not in done and (index.get(login) or {}).get("n", 0) <= 1  # already welcomed: no second ping
        text = verdict(day[login], date, ranks.get(login), first)
        poster(token, discussion, text)
        done[key] = 1
        done[f"join:{login}"] = 1  # the first verdict was the welcome; later ones never @mention
        posted += 1
        write_json(path, {"done": done}, indent=0)  # saved as we go: a crash never causes a double post
        time.sleep(pause)
    print(f"feed: {posted} comments posted, {len(todo) - posted} waiting")
    return posted

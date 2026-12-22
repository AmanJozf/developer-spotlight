"""The Developer Arrival Feed: one permanent GitHub Discussion, one short comment when someone joins and
one when someone is evaluated. Invited (seeded) developers get no comment, because nobody asked them.

`feed.json` on the data branch remembers what was posted, so a re-run never posts twice. The first run only
records what already exists, it does not flood the thread with history.
"""
import json
import time
import urllib.request
from pathlib import Path

from . import ACTIVE_DAYS, NAME, OWNER, SITE
from .pipeline import read_day, read_json, write_json
from .render import mdesc

TITLE = "🎉 Developer Arrival Feed"
PER_RUN = 20       # GitHub rate-limits comment creation; the rest waits for the next run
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


def welcome(login):
    return (f"### 🎉 Welcome, @{login}!\n\n"
            f"You're in. The AI judge reads your profile once a day for {ACTIVE_DAYS} days, so your first verdict "
            f"lands here within minutes.\n\n"
            f"👉 [Your page]({SITE}/u/?u={login}) · [Today's board]({SITE}/)")


def verdict(rec, date):
    login = rec["login"]
    best = max(rec.get("scores") or [{"s": 0, "f": "", "e": ""}], key=lambda s: s["s"])
    line = mdesc(rec.get("verdict") or "")
    if len(line) > 150:
        line = line[:147].rsplit(" ", 1)[0] + "…"
    return (f"### {mdesc(rec['emoji'])} {mdesc(rec['title'])}\n"
            f"[@{login}]({SITE}/u/?u={login}) · **{rec['overall']}**/100 · best at {mdesc(best['e'])} "
            f"{mdesc(best['f'])} ({best['s']})\n\n"
            f"> _{line}_\n\n"
            f"[Full verdict]({SITE}/u/?u={login}) · [All of {date}]({SITE}/days/{date}.html)")


def sync(data, index, date, token, poster=post_comment, discussion=None, pause=PAUSE):
    """Post what is new. Returns how many comments were posted."""
    path = Path(data) / "feed.json"
    state = read_json(path, None)
    day = read_day(data, date)
    keys_now = {f"join:{l}": f"{l}" for l, e in index.items() if not e.get("seed")}
    keys_now.update({f"eval:{l}:{date}": l for l, r in day.items() if not r.get("declined")})
    if state is None:  # first run: create the thread, remember the past, do not announce it
        if token and poster is post_comment:
            find_or_create_discussion(token)
        write_json(path, {"done": {k: 1 for k in keys_now}}, indent=0)
        return 0
    done = state["done"]
    todo = [(k, l) for k, l in keys_now.items() if k not in done]
    todo.sort(key=lambda kl: (not kl[0].startswith("join:"), kl[1]))  # welcomes before verdicts
    if not todo:
        return 0
    discussion = discussion or find_or_create_discussion(token)
    posted = 0
    for key, login in todo[:PER_RUN]:
        text = welcome(login) if key.startswith("join:") else verdict(day[login], date)
        poster(token, discussion, text)
        done[key] = 1
        posted += 1
        write_json(path, {"done": done}, indent=0)  # saved as we go: a crash never causes a double post
        time.sleep(pause)
    print(f"feed: {posted} comments posted, {len(todo) - posted} waiting")
    return posted

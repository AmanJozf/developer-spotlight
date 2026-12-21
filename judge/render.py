"""Turn the data branch into things people look at.

  README.md          the repository front page (committed to main)
  _site/             GitHub Pages: today, one static page per past day,
                     a profile page, and a badge and a card per member

Ranks are per day: a verdict is ranked among everyone judged that same day.
Scores from different days use different categories and are never compared.
Every string from a profile or from the model is escaped on the way out.
"""
import hashlib
import html
import json
import shutil
from pathlib import Path

from . import ACTIVE_DAYS, MAX_README_DEVS, REPO, REPO_URL, SITE
from .pipeline import read_day, read_json

TAGLINE = "AI judges your GitHub profile on things nobody thought were worth judging."
MEDALS = {1: "🥇", 2: "🥈", 3: "🥉"}
DIRECTORY_SIZE = 180


def esc(text):
    return html.escape(str(text), quote=True)


def mdesc(text):
    """Escape for Markdown files: HTML-escape, then defuse Markdown syntax."""
    out = esc(text)
    for ch in "\\*_[]`|~#":
        out = out.replace(ch, f"&#{ord(ch)};")
    return out


def avatar(login, size):
    return f"https://github.com/{login}.png?size={size}"


def load(data):
    data = Path(data)
    index = read_json(data / "index.json", {})
    dates = sorted((p.stem for p in (data / "days").glob("*.jsonl")), reverse=True)
    days = {}
    for date in dates:
        # Members who deleted their file disappear from every page.
        recs = [r for r in read_day(data, date).values() if r["login"] in index]
        days[date] = sorted(recs, key=lambda r: (-r.get("overall", -1), r["login"]))
    factors = {p.stem: read_json(p, {}) for p in (data / "factors").glob("*.json")}
    return index, days, factors


def load_shots(data):
    shots = read_json(Path(data) / "shots" / "index.json", {})
    index = read_json(Path(data) / "index.json", {})
    return {l: s for l, s in shots.items() if l in index}


def eligible(records):
    return [r for r in records if not r.get("declined") and not r.get("unsafe")]


def ranks_for(days):
    """{date: {login: (rank, total)}}. Rank 1 is the highest score of that day."""
    out = {}
    for date, recs in days.items():
        ok = sorted(eligible(recs), key=lambda r: (-r["overall"], r["login"]))
        out[date] = {r["login"]: (i + 1, len(ok)) for i, r in enumerate(ok)}
    return out


def top_n(records, n=10):
    return sorted(eligible(records), key=lambda r: (-r["overall"], r["login"]))[:n]


def featured(records, date, count):
    """A pseudo-random pick anyone can reproduce: rank by sha256(date + login), take the
    first few. Not the top scores. Adding members only changes the margin of the list."""
    pool = eligible(records)
    pool.sort(key=lambda r: hashlib.sha256(f"{date}/{r['login']}".encode()).hexdigest())
    return pool[:count]


def winners(records, fac):
    """Highest score per category of one day. Only meaningful within that day."""
    out = []
    for f in fac.get("factors", []):
        best = None
        for r in eligible(records):
            for sc in r["scores"]:
                if sc["f"] == f["name"] and (best is None or sc["s"] > best[1]["s"]):
                    best = (r, sc)
        if best:
            out.append((f, best[0], best[1]))
    return out


def shot_url(shots, login):
    sha = shots.get(login)
    return f"https://raw.githubusercontent.com/{REPO}/data/shots/{login[:2]}/{login}.jpg?v={sha[:7]}" if sha else None


def members_recent_first(index):
    return sorted(index, key=lambda l: (index[l].get("d") or "", l), reverse=True)


def latest_day(days, today):
    return today if days.get(today) else next((d for d in days if days[d]), today)


# ---------------------------------------------------------------- README

def readme(data, today):
    index, days, factors = load(data)
    shots = load_shots(data)
    latest = latest_day(days, today)
    shown = days.get(latest, [])
    ranks = ranks_for(days).get(latest, {})
    fac = factors.get(latest) or factors.get(today) or {}
    join = f"{REPO_URL}/new/main/profiles?filename=YOUR-USERNAME.json&value=%7B%22v%22%3A%201%7D"
    verdicts = sum(len(v) for v in days.values())

    out = [f"""<div align="center">

# 🔦 Developer Spotlight

### {TAGLINE}

**New categories every day, invented by the AI. Every developer deserves to be discovered.**

[**Join in 60 seconds**](#-join) · [**Today's verdicts**]({SITE}/) · [**Every past day**]({SITE}/days/)

`{len(index)}` developers · `{verdicts}` verdicts · `{len(days)}` days

[![Stars](https://img.shields.io/github/stars/{REPO}?style=flat&color=7c3aed)]({REPO_URL}/stargazers)
[![Forks](https://img.shields.io/github/forks/{REPO}?style=flat&color=7c3aed)]({REPO_URL}/forks)
[![Last verdict](https://img.shields.io/github/last-commit/{REPO}/data?label=last%20verdict&color=ec4899)]({REPO_URL}/commits/data)
[![License](https://img.shields.io/github/license/{REPO}?color=555)](LICENSE)
[![Judged by Gemini](https://img.shields.io/badge/judged%20by-Gemini-4285f4)](https://ai.google.dev/)

</div>

## 📑 Contents

[Categories](#-categories-of-{latest}) · [Top 10](#-top-10-of-{latest}) · [Spotlight](#-spotlight) · [Directory](#-directory) · [Winners](#-category-winners) · [Join](#-join) · [Badges](#-put-your-award-in-your-profile-readme) · [Tips](#-make-your-profile-readme-stand-out) · [Widgets](#-widgets-for-your-profile) · [Everyone](#-everyone-who-joined) · [How it works](#-how-it-works)

## 🎲 Categories of {latest}
"""]
    if fac.get("factors"):
        out.append("Nobody picked these. The AI invents five new ones each day"
                   + (f" (theme: *{mdesc(fac['theme'])}*)" if fac.get("theme") else "") + ".\n")
        out.append("| | Category | A high score means |\n|---|---|---|")
        out += [f"| {mdesc(f['emoji'])} | **{mdesc(f['name'])}** | {mdesc(f['question'])} |" for f in fac["factors"]]
    else:
        out.append("The first categories appear with the first daily run.")

    out.append(f"\n## 🏅 Top 10 of {latest}\n")
    top = top_n(shown, 10)
    if top:
        out.append(f"Highest overall score among {len(ranks)} developers judged that day. "
                   "Rank only compares within one day, because every day has new categories.\n")
        out.append("| # | | Developer | Award | Score |\n|---|---|---|---|---|")
        for i, r in enumerate(top, 1):
            l = esc(r["login"])
            out.append(f'| {MEDALS.get(i, i)} | <img src="{avatar(l, 48)}" width="24" height="24" alt=""> '
                       f'| [@{l}]({SITE}/u/?u={l}) | {mdesc(r["emoji"])} {mdesc(r["title"])} | **{r["overall"]}** |')
    else:
        out.append("Nobody has been judged yet. Be the first.")

    out.append("\n## ✨ Spotlight\n")
    picks = featured(shown, latest, 10)
    if picks:
        out.append(f"A pseudo-random pick of {latest}, reproducible from the date, not a ranking. "
                   f"[All {len(shown)} verdicts of the day]({SITE}/days/{latest}.html).\n")
        cells = []
        for r in picks:
            l = esc(r["login"])
            shot = shot_url(shots, r["login"])
            cells.append(
                f'<td width="50%" valign="top"><a href="{SITE}/u/?u={l}"><img src="{avatar(l, 64)}" width="32" height="32" alt=""> <b>@{l}</b></a><br>'
                f'{mdesc(r["emoji"])} <b>{mdesc(r["title"])}</b> · {r["overall"]}<br><sub>{mdesc(r["verdict"])}</sub>'
                + (f'<br><a href="https://github.com/{l}"><img src="{shot}" width="100%" alt="README of {l}"></a>' if shot else "")
                + "</td>")
        rows = ["<table>"]
        for i in range(0, len(cells), 2):
            pair = cells[i:i + 2]
            rows.append("<tr>" + "".join(pair) + ("<td></td>" if len(pair) == 1 else "") + "</tr>")
        rows.append("</table>")
        out.append("\n".join(rows))

    out.append("\n## 🗂 Directory\n")
    pool = eligible(shown)[:DIRECTORY_SIZE]
    if pool:
        out.append(f"Everyone judged on {latest}, best score first. Click a face for the full verdict.\n")
        rows = ['<table>']
        for i in range(0, len(pool), 6):
            cells = []
            for r in pool[i:i + 6]:
                l = esc(r["login"])
                rk = ranks.get(r["login"], (0, 0))[0]
                cells.append(f'<td align="center" width="16%"><a href="{SITE}/u/?u={l}"><img src="{avatar(l, 80)}" width="48" height="48" alt="{l}"><br>'
                             f'<sub><b>@{l}</b></sub></a><br><sub>{mdesc(r["emoji"])} {r["overall"]} · #{rk}</sub></td>')
            cells += ["<td></td>"] * (6 - len(cells))
            rows.append("<tr>" + "".join(cells) + "</tr>")
        rows.append("</table>")
        out.append("\n".join(rows))
        if len(eligible(shown)) > DIRECTORY_SIZE:
            out.append(f"\n…and {len(eligible(shown)) - DIRECTORY_SIZE} more on [the site]({SITE}/#everyone).")

    out.append("\n## 🥇 Category winners\n")
    wins = winners(shown, fac)
    if wins:
        out.append(f"Highest score in each of {latest}'s categories.\n")
        out.append("| Category | Winner | Score | Why |\n|---|---|---|---|")
        for f, r, sc in wins:
            out.append(f"| {mdesc(f['emoji'])} **{mdesc(f['name'])}** | [@{esc(r['login'])}]({SITE}/u/?u={esc(r['login'])}) | {sc['s']} | {mdesc(sc['r'])} |")
    else:
        out.append("Winners appear after the first verdicts.")

    out.append(f"""
## 🚀 Join

No install, no sign-up, works from your phone.

1. [**Create your file**]({join}) in `profiles/`. Name it `your-username.json` (your GitHub username, lowercase). Content: `{{"v": 1}}`
2. Click **Commit changes**, then **Create pull request**. A bot checks it and merges it within about 10 minutes.
3. Your verdict shows up at `{SITE}/u/?u=your-username` shortly after that.

You are then judged **once a day for {ACTIVE_DAYS} days**, each day on that day's new categories.

**The top 10 of each day get an @mention** in a new [issue]({REPO_URL}/issues) with their badge, ready to paste.

**Changed your README or avatar? Want back in after {ACTIVE_DAYS} days?** Edit your file and raise the number: `{{"v": 2}}`. That starts a fresh {ACTIVE_DAYS} days.

**Want out?** Delete your file with a pull request. Your verdicts disappear from the site.

## 🏅 Put your award in your profile README

The badge shows your award, your score and your rank of the day. It updates by itself after each verdict.

```markdown
[![Developer Spotlight]({SITE}/badge/your-username.svg)]({SITE}/u/?u=your-username)
```

Prefer a card with all five scores?

```markdown
[![Developer Spotlight]({SITE}/card/your-username.svg)]({SITE}/u/?u=your-username)
```

## 💡 Make your profile README stand out

The judge reads your README, avatar, name and bio. Things that tend to make a profile memorable:

- A first line with a personality, not a job title.
- One real story or oddly specific fact instead of a skills list.
- An avatar that is a deliberate choice.
- Fewer badges, better placed. A wall of icons reads as noise.
- Changed it? Raise `v` in your profile file to be judged again.

New to profile READMEs? Create a repository named exactly like your username, add a `README.md`, and GitHub shows it on your profile.

## 🧰 Widgets for your profile

| Widget | What it does |
|---|---|
| [github-readme-stats](https://github.com/anuraghazra/github-readme-stats) | Stats and language cards |
| [readme-typing-svg](https://github.com/DenverCoder1/readme-typing-svg) | Animated typing text |
| [github-readme-streak-stats](https://github.com/DenverCoder1/github-readme-streak-stats) | Contribution streak card |
| [github-profile-trophy](https://github.com/ryo-ma/github-profile-trophy) | Trophies for your activity |
| [skill-icons](https://github.com/tandpfun/skill-icons) | Tech icons in one line |
| [capsule-render](https://github.com/kyechan99/capsule-render) | Headers and footers |
| [shields.io](https://shields.io/) | Badges |

(We never use popularity numbers in a verdict. Show them if you like; the judge ignores them.)

## 👥 Everyone who joined
""")
    members = members_recent_first(index)
    if members:
        wall = [f'<a href="{SITE}/u/?u={l}"><img src="{avatar(l, 64)}" width="40" height="40" alt="{l}" title="@{l}"></a>'
                for l in map(esc, members[:MAX_README_DEVS])]
        out.append("<p>\n" + "\n".join(wall) + "\n</p>")
        if len(members) > MAX_README_DEVS:
            out.append(f"\n…and {len(members) - MAX_README_DEVS} more on [the site]({SITE}/#everyone).")
    else:
        out.append("This wall is waiting for its first face.")

    out.append(f"""
## 🔍 How it works

- **What is judged:** your profile README, avatar image, display name and bio. Nothing else.
- **What is ignored:** stars, followers, sponsors, contribution counts. The judge is told to disregard them.
- **Who is judged:** everyone who added themselves, every day for {ACTIVE_DAYS} days. A first group of developers with active, creative profile READMEs was invited to start the board. If you are one of them and want out, delete your file in `profiles/` with a pull request or open an issue.
- **Ranks:** per day, by overall score. Different days have different categories, so ranks never carry over.
- **The categories:** invented by the AI once a day and saved before anyone is judged. See [`prompts/`](prompts/).
- **Everything is public:** the code, both prompts, and every result on the [`data` branch]({REPO_URL}/tree/data). The only secret is the API key.
- **Past days never change:** each day has a permanent page under [`{SITE}/days/`]({SITE}/days/).

Verdicts are AI-written entertainment about a README, not statements of fact about a person.
Run your own copy: see [CONTRIBUTING.md](CONTRIBUTING.md).
""")
    return "\n".join(out)


# ---------------------------------------------------------------- SVG

def _short(text, limit):
    text = str(text)
    return text if len(text) <= limit else text[:limit - 1].rstrip() + "…"


def _width(text):
    """Rough pixel width at 11px, so the badge can be sized without a font."""
    return sum(14 if ord(c) > 0x2000 else 7.0 for c in text)


def badge_svg(entry, rank=None):
    left = "Developer Spotlight"
    if entry.get("t"):
        parts = []
        if rank:
            parts.append(f"#{rank[0]} of {rank[1]}")
        parts.append(f"{entry['e']} {_short(entry['t'], 28)}")
        parts.append(str(entry["s"]))
        right = " · ".join(parts)
    else:
        right = "awaiting verdict"
    lw, rw = int(_width(left)) + 20, int(_width(right)) + 18
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{lw + rw}" height="24" role="img" aria-label="{esc(left)}: {esc(right)}">'
        '<defs><linearGradient id="g" x1="0" x2="1"><stop offset="0" stop-color="#7c3aed"/><stop offset="1" stop-color="#ec4899"/></linearGradient></defs>'
        f'<rect width="{lw + rw}" height="24" rx="6" fill="#141824"/>'
        f'<rect x="{lw}" width="{rw}" height="24" rx="6" fill="url(#g)"/><rect x="{lw}" width="8" height="24" fill="url(#g)"/>'
        f'<g fill="#fff" font-family="Verdana,Geneva,DejaVu Sans,sans-serif" font-size="11" text-anchor="middle">'
        f'<text x="{lw / 2}" y="16" fill="#c9d1e3">🔦 {esc(left)}</text>'
        f'<text x="{lw + rw / 2}" y="16" font-weight="bold">{esc(right)}</text></g></svg>')


def card_svg(login, rec, rank=None):
    rows = []
    for i, s in enumerate(rec["scores"][:5]):
        y = 104 + i * 20
        rows.append(
            f'<text x="24" y="{y}" fill="#c9d1e3" font-size="12">{esc(_short(s["f"], 34))}</text>'
            f'<rect x="270" y="{y - 9}" width="150" height="8" rx="4" fill="#2b3245"/>'
            f'<rect x="270" y="{y - 9}" width="{150 * s["s"] / 100:.0f}" height="8" rx="4" fill="url(#g)"/>'
            f'<text x="456" y="{y}" fill="#fff" font-size="12" text-anchor="end">{s["s"]}</text>')
    rk = f"#{rank[0]} of {rank[1]} today" if rank else ""
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" width="480" height="212" viewBox="0 0 480 212" role="img" '
        f'aria-label="Developer Spotlight: {esc(rec["title"])}, {rec["overall"]}">'
        '<defs><linearGradient id="g" x1="0" x2="1"><stop offset="0" stop-color="#7c3aed"/><stop offset="1" stop-color="#ec4899"/></linearGradient></defs>'
        '<rect x="1" y="1" width="478" height="210" rx="14" fill="#141824" stroke="url(#g)" stroke-width="2"/>'
        '<g font-family="Segoe UI,Helvetica,Arial,sans-serif">'
        f'<text x="24" y="32" fill="#8b93a7" font-size="11" letter-spacing="1">DEVELOPER SPOTLIGHT · {esc(rec["date"])}</text>'
        f'<text x="24" y="60" fill="#fff" font-size="19" font-weight="bold">{esc(rec["emoji"])} {esc(_short(rec["title"], 30))}</text>'
        f'<text x="24" y="80" fill="#8b93a7" font-size="12">@{esc(login)}</text>'
        f'<text x="456" y="62" fill="#fff" font-size="30" font-weight="bold" text-anchor="end">{rec["overall"]}</text>'
        f'<text x="456" y="80" fill="#c4b5fd" font-size="12" text-anchor="end">{esc(rk)}</text>'
        + "".join(rows) + '</g></svg>')


# ---------------------------------------------------------------- site

CSS = """
:root{--bg:#07080d;--panel:rgba(255,255,255,.04);--panel2:rgba(255,255,255,.07);--line:rgba(255,255,255,.09);--text:#eef0f8;--dim:#9aa3bb;--a:#a78bfa;--b:#ec4899;--g:linear-gradient(90deg,#8b5cf6,#ec4899)}
*{box-sizing:border-box}html{scroll-behavior:smooth}
body{margin:0;color:var(--text);background:var(--bg);font:16px/1.55 ui-sans-serif,system-ui,-apple-system,"Segoe UI",Inter,Roboto,sans-serif;
 background-image:radial-gradient(900px 500px at 15% -5%,rgba(139,92,246,.22),transparent 60%),radial-gradient(800px 480px at 90% 0%,rgba(236,72,153,.16),transparent 60%);background-repeat:no-repeat}
a{color:var(--a);text-decoration:none}a:hover{text-decoration:underline}
nav{position:sticky;top:0;z-index:5;display:flex;gap:6px;align-items:center;padding:12px 24px;backdrop-filter:blur(14px);background:rgba(7,8,13,.7);border-bottom:1px solid var(--line);flex-wrap:wrap}
nav .brand{font-weight:800;font-size:18px;color:var(--text);margin-right:auto}nav .brand:hover{text-decoration:none}
nav a.l{color:var(--dim);padding:6px 12px;border-radius:999px;font-size:15px}nav a.l:hover{background:var(--panel2);color:var(--text);text-decoration:none}
nav a.cta{background:var(--g);color:#fff;font-weight:700;padding:7px 16px;border-radius:999px}nav a.cta:hover{text-decoration:none;filter:brightness(1.1)}
main{max-width:1180px;margin:0 auto;padding:8px 24px 24px}
.hero{text-align:center;padding:72px 0 28px}
.pill{display:inline-block;border:1px solid var(--line);background:var(--panel);color:var(--dim);border-radius:999px;padding:5px 14px;font-size:13px;margin-bottom:22px}
.hero h1{font-size:clamp(38px,6vw,68px);line-height:1.05;margin:0 0 18px;letter-spacing:-.03em}
.grad{background:var(--g);-webkit-background-clip:text;background-clip:text;color:transparent}
.hero p{color:var(--dim);font-size:19px;margin:0 auto 28px;max-width:640px}
.btns{display:flex;gap:12px;justify-content:center;flex-wrap:wrap}
.btn{display:inline-block;background:var(--g);color:#fff;font-weight:700;padding:12px 26px;border-radius:999px;box-shadow:0 8px 30px rgba(139,92,246,.35)}.btn:hover{text-decoration:none;filter:brightness(1.1)}
.btn.ghost{background:var(--panel);box-shadow:none;border:1px solid var(--line);color:var(--text)}
.stats{display:flex;gap:14px;justify-content:center;margin:40px 0 8px;flex-wrap:wrap}
.stat{background:var(--panel);border:1px solid var(--line);border-radius:16px;padding:14px 26px;min-width:130px}.stat b{display:block;font-size:30px;letter-spacing:-.02em}.stat span{color:var(--dim);font-size:14px}
h2{margin:60px 0 6px;font-size:28px;letter-spacing:-.02em}.sub{color:var(--dim);margin:0 0 20px}
.factors{display:grid;grid-template-columns:repeat(auto-fit,minmax(200px,1fr));gap:12px}
.factor{background:var(--panel);border:1px solid var(--line);border-radius:16px;padding:16px;transition:.2s}.factor:hover{background:var(--panel2);transform:translateY(-2px)}
.factor i{font-style:normal;font-size:26px}.factor b{display:block;margin:6px 0 4px}.factor span{color:var(--dim);font-size:14px}
.lb{display:grid;gap:8px}
.lbrow{display:grid;grid-template-columns:46px 44px 1fr auto;gap:14px;align-items:center;background:var(--panel);border:1px solid var(--line);border-radius:16px;padding:10px 18px 10px 12px;color:var(--text);transition:.2s}
.lbrow:hover{background:var(--panel2);text-decoration:none;transform:translateX(3px)}
.lbrow .rk{font-size:22px;font-weight:800;text-align:center;color:var(--dim)}.lbrow img{border-radius:50%;display:block}
.lbrow b{display:block;line-height:1.25}.lbrow small{color:var(--dim)}.lbrow .sc{font-size:24px;font-weight:800}
.lbrow:nth-child(-n+3){border-color:rgba(167,139,250,.35);background:linear-gradient(90deg,rgba(139,92,246,.14),rgba(236,72,153,.06))}
.cards{display:grid;grid-template-columns:repeat(auto-fill,minmax(340px,1fr));gap:16px}
.card{background:var(--panel);border:1px solid var(--line);border-radius:18px;padding:18px;color:var(--text);display:block;transition:.2s}
.card:hover{border-color:rgba(167,139,250,.6);transform:translateY(-3px);text-decoration:none;box-shadow:0 14px 40px rgba(0,0,0,.4)}
.top{display:flex;gap:12px;align-items:center}.top img{border-radius:50%}.top div{flex:1;min-width:0}.top b{display:block;font-size:17px;line-height:1.25}.top span{color:var(--dim);font-size:14px}
.top .score{flex:none}.score{font-size:28px;font-weight:800;letter-spacing:-.02em}
.card p{color:#cfd5e8;font-size:14.5px;margin:12px 0}
.shot{width:100%;border:1px solid var(--line);border-radius:10px;margin:0 0 12px;display:block}
.tag{display:inline-block;font-size:12px;border:1px solid #f59e0b;color:#f59e0b;border-radius:999px;padding:1px 9px;margin-bottom:8px}
.chip{display:inline-block;font-size:12px;background:rgba(139,92,246,.18);color:#c4b5fd;border-radius:999px;padding:2px 10px;margin-left:6px;vertical-align:middle}
.bars{list-style:none;margin:0;padding:0;font-size:13px}.bars li{display:grid;grid-template-columns:1fr 90px 28px;gap:8px;align-items:center;margin:6px 0;color:var(--dim)}
.bars span{white-space:nowrap;overflow:hidden;text-overflow:ellipsis}.bars em{height:7px;border-radius:4px;background:rgba(255,255,255,.09);overflow:hidden;display:block}
.bars em i{display:block;height:100%;background:var(--g)}.bars b{color:var(--text);text-align:right}
.bars small{grid-column:1/-1;color:var(--dim);margin:-2px 0 4px}
.wins{display:grid;grid-template-columns:repeat(auto-fit,minmax(320px,1fr));gap:12px}
.win{background:var(--panel);border:1px solid var(--line);border-radius:16px;padding:16px}.win h3{margin:0 0 8px;font-size:16px}.win .who{display:flex;gap:10px;align-items:center;margin-bottom:6px}.win .who img{border-radius:50%}.win p{margin:0;color:var(--dim);font-size:14px}
.search{width:100%;max-width:460px;background:var(--panel);border:1px solid var(--line);color:var(--text);border-radius:999px;padding:12px 20px;font-size:16px;margin:0 0 18px;outline:none}.search:focus{border-color:var(--a)}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(172px,1fr));gap:10px}
.mem{background:var(--panel);border:1px solid var(--line);border-radius:14px;padding:12px;text-align:center;color:var(--text);transition:.2s;min-width:0}.mem:hover{background:var(--panel2);text-decoration:none;transform:translateY(-2px)}
.mem img{border-radius:50%;display:block;margin:0 auto 6px}.mem b{display:block;font-size:14px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}.mem small{color:var(--dim);font-size:12.5px;display:block;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.more{display:block;margin:20px auto 0;background:var(--panel);border:1px solid var(--line);color:var(--text);border-radius:999px;padding:10px 26px;font-size:15px;cursor:pointer}.more:hover{background:var(--panel2)}
.days{list-style:none;padding:0}.days li{padding:14px 0;border-bottom:1px solid var(--line);display:flex;gap:18px;flex-wrap:wrap}.days span{color:var(--dim)}
.pager{display:flex;justify-content:space-between;margin:28px 0}
.prof{display:flex;gap:20px;align-items:center;margin:40px 0 10px}.prof img{border-radius:50%}.prof h1{margin:0;font-size:34px;letter-spacing:-.02em}
pre{background:var(--panel);border:1px solid var(--line);border-radius:12px;padding:14px;overflow:auto;font-size:13px;margin:0 0 10px}
.copy{background:var(--panel2);border:1px solid var(--line);color:var(--text);border-radius:999px;padding:6px 16px;cursor:pointer;margin:0 0 14px;font-size:14px}
footer{color:var(--dim);font-size:14px;text-align:center;padding:48px 24px;border-top:1px solid var(--line);margin-top:72px}
@media(max-width:600px){.hero{padding-top:44px}.lbrow{grid-template-columns:34px 38px 1fr auto;gap:10px}.cards{grid-template-columns:1fr}}
"""


def page(title, body, base, script=""):
    return (
        '<!doctype html><html lang="en"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        f'<title>{esc(title)}</title><meta name="description" content="{esc(TAGLINE)}">'
        f'<meta property="og:title" content="{esc(title)}"><meta property="og:description" content="{esc(TAGLINE)}">'
        f'<style>{CSS}</style></head><body>'
        f'<nav><a class="brand" href="{base}./">🔦 Developer Spotlight</a>'
        f'<a class="l" href="{base}./">Today</a><a class="l" href="{base}days/">Every day</a>'
        f'<a class="l" href="{REPO_URL}">GitHub</a><a class="cta" href="{REPO_URL}#-join">Get judged</a></nav>'
        f'<main>{body}</main>'
        '<footer>Verdicts are AI-written entertainment about a README, not statements of fact about a person.<br>'
        f'Open source: <a href="{REPO_URL}">{esc(REPO)}</a></footer>{script}</body></html>')


def card(rec, base, reasons=False, shot=None, rank=None):
    l = esc(rec["login"])
    head = (f'<div class="top"><img src="{avatar(l, 96)}" width="48" height="48" alt="" loading="lazy"><div>'
            f'<b>{esc(rec.get("emoji", "🤐"))} {esc(rec.get("title", "The Unjudgeable"))}</b>'
            f'<span>@{l}' + (f'<i class="chip">#{rank[0]} of {rank[1]}</i>' if rank else "") + '</span></div>')
    if rec.get("declined"):
        return (f'<a class="card" href="{base}u/?u={l}">{head}</div>'
                '<p>The AI declined to judge this profile today.</p></a>')
    bars = "".join(
        f'<li><span>{esc(s["e"])} {esc(s["f"])}</span><em><i style="width:{int(s["s"])}%"></i></em><b>{int(s["s"])}</b>'
        + (f'<small>{esc(s["r"])}</small>' if reasons else "") + "</li>" for s in rec["scores"])
    tag = '<span class="tag">prompt injection attempt detected</span>' if rec.get("injection") else ""
    return (f'<a class="card" href="{base}u/?u={l}">{head}<div class="score">{rec["overall"]}</div></div>'
            f'<p>{esc(rec["verdict"])}</p>{tag}'
            + (f'<img class="shot" src="{esc(shot)}" alt="README of {l}" loading="lazy">' if shot else "")
            + f'<ul class="bars">{bars}</ul></a>')


def factors_html(fac):
    if not fac.get("factors"):
        return '<p class="sub">No categories were recorded for this day.</p>'
    return '<div class="factors">' + "".join(
        f'<div class="factor"><i>{esc(f["emoji"])}</i><b>{esc(f["name"])}</b><span>{esc(f["question"])}</span></div>'
        for f in fac["factors"]) + "</div>"


HOME_JS = """<script>
const grid=document.getElementById('grid'),q=document.getElementById('q'),more=document.getElementById('more');
let all=[],view=[],shown=0;const STEP=60;
const el=(t,x,c)=>{const e=document.createElement(t);if(x!=null)e.textContent=x;if(c)e.className=c;return e};
function add(){for(const m of view.slice(shown,shown+STEP)){const a=el('a',null,'mem');a.href='u/?u='+m[0];
  const i=el('img');i.src='https://github.com/'+m[0]+'.png?size=80';i.width=i.height=44;i.alt='';i.loading='lazy';
  a.append(i,el('b','@'+m[0]),el('small',m[2]?(m[1]+' '+m[3]+(m[4]?' · #'+m[4]:'')):'awaiting verdict'));grid.append(a)}
  shown=Math.min(view.length,shown+STEP);more.style.display=shown<view.length?'block':'none'}
function filter(){const s=q.value.trim().toLowerCase();view=s?all.filter(m=>m[0].includes(s)||(m[2]||'').toLowerCase().includes(s)):all;grid.textContent='';shown=0;add()}
fetch('api/members.json').then(r=>r.json()).then(d=>{all=d;filter()}).catch(()=>{grid.textContent='Could not load the member list.'});
q.addEventListener('input',filter);more.addEventListener('click',add);
</script>"""


USER_JS = """<script>
const SITE=__SITE__;
const u=(new URLSearchParams(location.search).get('u')||'').toLowerCase();
const root=document.getElementById('user');
const el=(tag,text,cls)=>{const e=document.createElement(tag);if(text!=null)e.textContent=text;if(cls)e.className=cls;return e};
function show(rec){
  const c=el('div',null,'card');const top=el('div',null,'top');const d=el('div');
  const sp=el('span',rec.date);if(rec.r)sp.append(el('i','#'+rec.r+' of '+rec.n,'chip'));
  d.append(el('b',(rec.emoji||'')+' '+(rec.title||'The AI declined to judge this day')),sp);
  top.append(d);if(!rec.declined)top.append(el('div',rec.overall,'score'));c.append(top);
  if(rec.declined)return c;
  c.append(el('p',rec.verdict));
  if(rec.injection)c.append(el('span','prompt injection attempt detected','tag'));
  const ul=el('ul',null,'bars');
  for(const s of rec.scores){const li=el('li');const em=el('em');const i=el('i');i.style.width=s.s+'%';em.append(i);
    li.append(el('span',s.e+' '+s.f),em,el('b',s.s),el('small',s.r));ul.append(li)}
  c.append(ul);return c}
function snippet(label,text){const w=el('div');w.append(el('h2',label),el('pre',text));
  const b=el('button','Copy','copy');b.onclick=()=>{navigator.clipboard.writeText(text);b.textContent='Copied';setTimeout(()=>b.textContent='Copy',1500)};w.append(b);return w}
if(!/^[a-z0-9][a-z0-9-]{0,38}$/.test(u)){root.textContent='No developer given.'}
else fetch('../api/u/'+u.slice(0,2)+'/'+u+'.json').then(r=>{if(!r.ok)throw 0;return r.json()}).then(d=>{
  document.title='@'+u+' · Developer Spotlight';root.textContent='';
  const p=el('div',null,'prof');const img=el('img');img.src='https://github.com/'+u+'.png?size=160';img.width=84;img.height=84;img.alt='';
  const t=el('div');const h=el('h1',d.name||u);const a=el('a','@'+u);a.href='https://github.com/'+u;t.append(h,a);p.append(img,t);root.append(p);
  if(d.active_until)root.append(el('p',new Date(d.active_until)>new Date()?'In the daily round until '+d.active_until.slice(0,10)+'.':'Not in the daily round. Raise the number in your profile file to come back.','sub'));
  const link=SITE+'/u/?u='+u;
  root.append(snippet('Your badge','[![Developer Spotlight]('+SITE+'/badge/'+u+'.svg)]('+link+')'));
  root.append(el('h2','Verdicts'));const g=el('div',null,'cards');for(const r of d.history)g.append(show(r));root.append(g);
}).catch(()=>{root.textContent='@'+u+' has no verdict yet. New members are judged within minutes.'});
</script>"""


def site(data, out, today):
    data, out = Path(data), Path(out)
    index, days, factors = load(data)
    shots = load_shots(data)
    ranks = ranks_for(days)
    shutil.rmtree(out, ignore_errors=True)
    for sub in ("days", "u", "badge", "card", "api"):
        (out / sub).mkdir(parents=True, exist_ok=True)
    (out / ".nojekyll").write_text("")

    latest = latest_day(days, today)
    recs = days.get(latest, [])
    fac = factors.get(latest, {})
    verdicts = sum(len(v) for v in days.values())
    body = [
        '<div class="hero"><span class="pill">🔦 AI judges · new categories every day</span>'
        '<h1>Every developer deserves<br>to be <span class="grad">spotlighted</span></h1>'
        f'<p>{esc(TAGLINE)} Add yourself with one tiny pull request.</p>'
        f'<div class="btns"><a class="btn" href="{REPO_URL}#-join">Get judged</a><a class="btn ghost" href="#everyone">Browse developers</a></div>'
        f'<div class="stats"><div class="stat"><b>{len(index)}</b><span>developers</span></div>'
        f'<div class="stat"><b>{verdicts}</b><span>verdicts</span></div><div class="stat"><b>{len(days)}</b><span>days</span></div></div></div>',
        f'<h2>Categories of {latest}</h2><p class="sub">Invented by the AI that morning'
        + (f': {esc(fac["theme"])}' if fac.get("theme") else "") + '.</p>',
        factors_html(fac),
    ]
    top = top_n(recs, 10)
    if top:
        body.append(f'<h2>Top 10 of {latest}</h2><p class="sub">Highest overall score among {len(ranks.get(latest, {}))} developers. '
                    'Ranks only compare within one day.</p><div class="lb">'
                    + "".join(
                        f'<a class="lbrow" href="u/?u={esc(r["login"])}"><span class="rk">{MEDALS.get(i, i)}</span>'
                        f'<img src="{avatar(esc(r["login"]), 88)}" width="44" height="44" alt="" loading="lazy">'
                        f'<div><b>{esc(r["emoji"])} {esc(r["title"])}</b><small>@{esc(r["login"])}</small></div>'
                        f'<span class="sc">{r["overall"]}</span></a>' for i, r in enumerate(top, 1)) + "</div>")
        wins = winners(recs, fac)
        if wins:
            body.append('<h2>Category winners</h2><p class="sub">Highest score in each category of the day.</p><div class="wins">'
                        + "".join(f'<div class="win"><h3>{esc(f["emoji"])} {esc(f["name"])}</h3>'
                                  f'<a class="who" href="u/?u={esc(r["login"])}"><img src="{avatar(esc(r["login"]), 72)}" width="36" height="36" alt="">'
                                  f'<b>@{esc(r["login"])}</b><span class="chip">{sc["s"]}</span></a><p>{esc(sc["r"])}</p></div>'
                                  for f, r, sc in wins) + "</div>")
        picks = featured(recs, latest, 9)
        body.append('<h2>Spotlight</h2><p class="sub">A pseudo-random pick, reproducible from the date. Not a ranking.</p>'
                    '<div class="cards">' + "".join(
                        card(r, "", shot=shot_url(shots, r["login"]), rank=ranks[latest].get(r["login"])) for r in picks) + "</div>")
    else:
        body.append('<h2>Nobody has been judged yet</h2><p class="sub">Be the first.</p>')
    body.append(f'<h2 id="everyone">Everyone who joined</h2><p class="sub">{len(index)} developers.</p>'
                '<input id="q" class="search" type="search" placeholder="Search by username or award…" autocomplete="off">'
                '<div id="grid" class="grid">Loading…</div><button id="more" class="more" style="display:none">Show more</button>')
    (out / "index.html").write_text(page("Developer Spotlight", "".join(body), "", HOME_JS), encoding="utf-8")

    # Member list for the search grid: [login, emoji, title, score, rank, total]
    last, last_date = {}, {}
    for date in sorted(days):
        for r in days[date]:
            if not r.get("declined"):
                last[r["login"]], last_date[r["login"]] = r, date
    members = []
    for login in members_recent_first(index):
        r = last.get(login)
        rk = ranks.get(last_date.get(login), {}).get(login)
        members.append([login, r["emoji"], r["title"], r["overall"], rk[0] if rk else 0] if r else [login, "", "", 0, 0])
    (out / "api" / "members.json").write_text(json.dumps(members, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")

    # One permanent static page per day.
    dates = sorted(days)
    items = []
    for i, date in enumerate(dates):
        drecs, dfac = days[date], factors.get(date, {})
        prev = f'<a href="{dates[i - 1]}.html">← {dates[i - 1]}</a>' if i else "<span></span>"
        nxt = f'<a href="{dates[i + 1]}.html">{dates[i + 1]} →</a>' if i + 1 < len(dates) else "<span></span>"
        dtop = top_n(drecs, 10)
        board = ('<h2>Top 10</h2><div class="lb">' + "".join(
            f'<a class="lbrow" href="../u/?u={esc(r["login"])}"><span class="rk">{MEDALS.get(j, j)}</span>'
            f'<img src="{avatar(esc(r["login"]), 88)}" width="44" height="44" alt="" loading="lazy">'
            f'<div><b>{esc(r["emoji"])} {esc(r["title"])}</b><small>@{esc(r["login"])}</small></div>'
            f'<span class="sc">{r["overall"]}</span></a>' for j, r in enumerate(dtop, 1)) + "</div>") if dtop else ""
        dbody = (f'<h1 style="font-size:40px;margin:40px 0 4px">{date}</h1><p class="sub">{len(drecs)} developers judged'
                 + (f' · {esc(dfac["theme"])}' if dfac.get("theme") else "")
                 + (f' · model {esc(dfac["model"])}' if dfac.get("model") else "") + '</p>'
                 + factors_html(dfac) + board + '<h2>All verdicts</h2><div class="cards">'
                 + "".join(card(r, "../", reasons=True, rank=ranks[date].get(r["login"])) for r in drecs)
                 + f'</div><div class="pager">{prev}{nxt}</div>')
        (out / "days" / f"{date}.html").write_text(page(f"{date} · Developer Spotlight", dbody, "../"), encoding="utf-8")
        names = ", ".join(f["name"] for f in dfac.get("factors", []))
        items.append(f'<li><a href="{date}.html"><b>{date}</b></a><span>{len(drecs)} judged</span><span>{esc(names)}</span></li>')
    dbody = ('<h1 style="font-size:40px;margin:40px 0 4px">Every day</h1><p class="sub">Each day keeps its own permanent page.</p><ul class="days">'
             + "".join(reversed(items)) + "</ul>") if items else '<h1>Every day</h1><p class="sub">No days yet.</p>'
    (out / "days" / "index.html").write_text(page("Every day · Developer Spotlight", dbody, "../"), encoding="utf-8")

    # Profile page: one static file that loads a member's JSON by name.
    (out / "u" / "index.html").write_text(
        page("Developer Spotlight", '<div id="user">Loading…</div>', "../", USER_JS.replace("__SITE__", json.dumps(SITE))),
        encoding="utf-8")
    users = data / "users"
    if users.exists():
        for f in users.glob("*/*.json"):
            u = read_json(f, None)
            if not u or u.get("login") not in index:
                continue
            for h in u.get("history", []):
                rk = ranks.get(h.get("date"), {}).get(u["login"])
                if rk:
                    h["r"], h["n"] = rk
            dest = out / "api" / "u" / f.parent.name
            dest.mkdir(parents=True, exist_ok=True)
            (dest / f.name).write_text(json.dumps(u, ensure_ascii=False), encoding="utf-8")

    # A badge for every member, a card for everyone with a verdict.
    for login, entry in index.items():
        rk = ranks.get(last_date.get(login), {}).get(login)
        (out / "badge" / f"{login}.svg").write_text(badge_svg(entry, rk), encoding="utf-8")
        if login in last:
            (out / "card" / f"{login}.svg").write_text(card_svg(login, last[login], rk), encoding="utf-8")

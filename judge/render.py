"""Turn the data branch into things people look at.

  README.md          the repository front page (committed to main)
  _site/             GitHub Pages: today, one static page per past day,
                     a profile page, and a badge and a card per member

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


def featured(records, date, count):
    """A pseudo-random pick anyone can reproduce: rank by sha256(date + login), take the
    first few. Not the top scores. Adding members only changes the margin of the list."""
    pool = [r for r in records if not r.get("declined") and not r.get("unsafe")]
    pool.sort(key=lambda r: hashlib.sha256(f"{date}/{r['login']}".encode()).hexdigest())
    return pool[:count]


def winners(records, fac):
    """Highest score per category of one day. Only meaningful within that day."""
    out = []
    for f in fac.get("factors", []):
        best = None
        for r in records:
            if r.get("declined") or r.get("unsafe"):
                continue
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


# ---------------------------------------------------------------- README

def readme(data, today):
    index, days, factors = load(data)
    shots = load_shots(data)
    todays = days.get(today, [])
    latest = today if todays else next((d for d in days if days[d]), today)
    shown = days.get(latest, [])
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
[![Last commit](https://img.shields.io/github/last-commit/{REPO}/data?label=last%20verdict&color=ec4899)]({REPO_URL}/commits/data)
[![License](https://img.shields.io/github/license/{REPO}?color=555)](LICENSE)
[![Made with Gemini](https://img.shields.io/badge/judged%20by-Gemini-4285f4)](https://ai.google.dev/)

</div>

## 📑 Contents

[Categories of the day](#-categories-of-{latest}) · [Spotlight](#-spotlight) · [Category winners](#-category-winners) · [Join](#-join) · [Badges](#-put-your-award-in-your-profile-readme) · [Tips](#-make-your-profile-readme-stand-out) · [Widgets](#-widgets-for-your-profile) · [Everyone](#-everyone-who-joined) · [How it works](#-how-it-works)

## 🎲 Categories of {latest}
"""]
    if fac.get("factors"):
        out.append("Nobody picked these. The AI invents five new ones each day"
                   + (f" (today's theme: *{mdesc(fac['theme'])}*)" if fac.get("theme") else "") + ".\n")
        out.append("| | Category | A high score means |\n|---|---|---|")
        out += [f"| {mdesc(f['emoji'])} | **{mdesc(f['name'])}** | {mdesc(f['question'])} |" for f in fac["factors"]]
    else:
        out.append("The first categories appear with the first daily run.")

    out.append(f"\n## ✨ Spotlight\n")
    picks = featured(shown, latest, 30)
    if picks:
        out.append(f"A pseudo-random pick of {latest}, reproducible from the date, not a ranking. "
                   f"[All {len(shown)} verdicts of the day]({SITE}/days/{latest}.html).\n")
        big, small = picks[:10], picks[10:]
        cells = []
        for r in big:
            l = esc(r["login"])
            shot = shot_url(shots, r["login"])
            cells.append(
                f'<td width="50%" valign="top"><a href="{SITE}/u/?u={l}"><img src="{avatar(l, 64)}" width="32" height="32" alt=""> <b>@{l}</b></a><br>'
                f'{mdesc(r["emoji"])} <b>{mdesc(r["title"])}</b> · {r["overall"]}<br><sub>{mdesc(r["verdict"])}</sub>'
                + (f'<br><a href="https://github.com/{l}"><img src="{shot}" width="100%" alt="README of {l}"></a>' if shot else "")
                + "</td>")
        rows = ["<table>"]
        for i in range(0, len(cells), 2):
            rows.append("<tr>" + "".join(cells[i:i + 2]) + ("<td></td>" if len(cells[i:i + 2]) == 1 else "") + "</tr>")
        rows.append("</table>")
        out.append("\n".join(rows))
        if small:
            rows = ["\n<table>", "<tr><th></th><th>Developer</th><th>Award</th><th>Score</th><th>The AI said</th></tr>"]
            for r in small:
                l = esc(r["login"])
                rows.append(
                    f'<tr><td><img src="{avatar(l, 80)}" width="40" height="40" alt=""></td>'
                    f'<td><a href="{SITE}/u/?u={l}">@{l}</a></td>'
                    f'<td>{mdesc(r["emoji"])} <b>{mdesc(r["title"])}</b></td>'
                    f'<td>{r["overall"]}</td><td>{mdesc(r["verdict"])}</td></tr>')
            rows.append("</table>")
            out.append("\n".join(rows))
    else:
        out.append("Nobody has been judged yet. Be the first.")

    out.append(f"\n## 🥇 Category winners\n")
    wins = winners(shown, fac)
    if wins:
        out.append(f"Highest score in each of {latest}'s categories. Scores only compare within one day.\n")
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

**Changed your README or avatar? Want back in after {ACTIVE_DAYS} days?** Edit your file and raise the number: `{{"v": 2}}`. That starts a fresh {ACTIVE_DAYS} days.

**Want out?** Delete your file with a pull request. Your verdicts disappear from the site.

## 🏅 Put your award in your profile README

```markdown
[![Developer Spotlight]({SITE}/badge/your-username.svg)]({SITE}/u/?u=your-username)
```

```markdown
[![Developer Spotlight]({SITE}/card/your-username.svg)]({SITE}/u/?u=your-username)
```

Both update by themselves after each verdict.

## 💡 Make your profile README stand out

The judge reads your README, avatar, name and bio. Things that tend to make a profile memorable:

- A first line with a personality, not a job title.
- One real story or oddly specific fact instead of a skills list.
- An avatar that is a deliberate choice.
- Fewer badges, better placed. A wall of icons reads as noise.
- Changed it? Raise `v` in your profile file to be judged again.

New to profile READMEs? Create a repository named exactly like your username, add a `README.md`, and GitHub shows it on your profile.
Looking for inspiration? See [awesome-github-profile-readme](https://github.com/abhisheknaiidu/awesome-github-profile-readme).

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
- **Who is judged:** only people who added themselves. Everyone active is judged every day; who gets shown on this page is a random pick seeded by the date.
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
    return sum(14 if ord(c) > 0x2000 else 7.4 for c in text)


def badge_svg(entry):
    left = "Developer Spotlight"
    right = f"{entry['e']} {_short(entry['t'], 40)} · {entry['s']}" if entry.get("t") else "awaiting verdict"
    lw, rw = int(_width(left)) + 20, int(_width(right)) + 16
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{lw + rw}" height="22" role="img" aria-label="{esc(left)}: {esc(right)}">'
        f'<rect width="{lw + rw}" height="22" rx="4" fill="#1f2430"/>'
        f'<rect x="{lw}" width="{rw}" height="22" rx="4" fill="#7c3aed"/><rect x="{lw}" width="6" height="22" fill="#7c3aed"/>'
        f'<g fill="#fff" font-family="Verdana,Geneva,DejaVu Sans,sans-serif" font-size="11" text-anchor="middle">'
        f'<text x="{lw / 2}" y="15">{esc(left)}</text>'
        f'<text x="{lw + rw / 2}" y="15" font-weight="bold">{esc(right)}</text></g></svg>')


def card_svg(login, rec):
    rows = []
    for i, s in enumerate(rec["scores"][:5]):
        y = 96 + i * 20
        rows.append(
            f'<text x="24" y="{y}" fill="#c9d1e3" font-size="12">{esc(_short(s["f"], 34))}</text>'
            f'<rect x="270" y="{y - 9}" width="150" height="8" rx="4" fill="#2b3245"/>'
            f'<rect x="270" y="{y - 9}" width="{150 * s["s"] / 100:.0f}" height="8" rx="4" fill="url(#g)"/>'
            f'<text x="456" y="{y}" fill="#fff" font-size="12" text-anchor="end">{s["s"]}</text>')
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" width="480" height="200" viewBox="0 0 480 200" role="img" '
        f'aria-label="Developer Spotlight: {esc(rec["title"])}, {rec["overall"]}">'
        '<defs><linearGradient id="g" x1="0" x2="1"><stop offset="0" stop-color="#7c3aed"/><stop offset="1" stop-color="#ec4899"/></linearGradient></defs>'
        '<rect x="1" y="1" width="478" height="198" rx="12" fill="#141824" stroke="url(#g)" stroke-width="2"/>'
        '<g font-family="Segoe UI,Helvetica,Arial,sans-serif">'
        f'<text x="24" y="30" fill="#8b93a7" font-size="11" letter-spacing="1">DEVELOPER SPOTLIGHT · {esc(rec["date"])}</text>'
        f'<text x="24" y="56" fill="#fff" font-size="19" font-weight="bold">{esc(rec["emoji"])} {esc(_short(rec["title"], 30))}</text>'
        f'<text x="24" y="74" fill="#8b93a7" font-size="12">@{esc(login)}</text>'
        f'<text x="456" y="58" fill="#fff" font-size="30" font-weight="bold" text-anchor="end">{rec["overall"]}</text>'
        + "".join(rows) + '</g></svg>')


# ---------------------------------------------------------------- site

CSS = """
:root{--bg:#0d1017;--panel:#141824;--line:#232a3b;--text:#e6e9f2;--dim:#8b93a7;--a:#a78bfa;--g:linear-gradient(90deg,#7c3aed,#ec4899)}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--text);font:16px/1.5 system-ui,-apple-system,Segoe UI,Roboto,sans-serif}
a{color:var(--a);text-decoration:none}a:hover{text-decoration:underline}
nav{display:flex;gap:20px;align-items:center;padding:14px 24px;border-bottom:1px solid var(--line);flex-wrap:wrap}
nav b{font-size:18px}nav span{flex:1}
main{max-width:1180px;margin:0 auto;padding:24px}
.hero{text-align:center;padding:36px 0 12px}.hero h1{font-size:44px;margin:0 0 8px;background:var(--g);-webkit-background-clip:text;background-clip:text;color:transparent}
.hero p{color:var(--dim);font-size:19px;margin:0 auto 20px;max-width:640px}
.btn{display:inline-block;background:var(--g);color:#fff;font-weight:700;padding:11px 22px;border-radius:999px}.btn:hover{text-decoration:none;filter:brightness(1.1)}
.stats{display:flex;gap:28px;justify-content:center;margin:24px 0;color:var(--dim);flex-wrap:wrap}.stats b{display:block;color:var(--text);font-size:26px}
h2{margin:40px 0 6px;font-size:24px}.sub{color:var(--dim);margin:0 0 16px}
.factors{display:grid;grid-template-columns:repeat(auto-fit,minmax(210px,1fr));gap:12px}
.factor{background:var(--panel);border:1px solid var(--line);border-radius:12px;padding:14px}.factor i{font-style:normal;font-size:24px}.factor b{display:block;margin:4px 0}.factor span{color:var(--dim);font-size:14px}
.cards{display:grid;grid-template-columns:repeat(auto-fill,minmax(330px,1fr));gap:14px}
.card{background:var(--panel);border:1px solid var(--line);border-radius:14px;padding:16px;color:var(--text);display:block}
.card:hover{border-color:#7c3aed;text-decoration:none}
.top{display:flex;gap:12px;align-items:center}.top img{border-radius:50%}.top div{flex:1;min-width:0}.top .score{flex:none}.top b{display:block;font-size:17px}.top span{color:var(--dim);font-size:14px}
.score{font-size:26px;font-weight:800}
.shot{width:100%;border:1px solid var(--line);border-radius:8px;margin:0 0 10px;display:block}
table.win{width:100%;border-collapse:collapse}.win td{padding:8px;border-bottom:1px solid var(--line);vertical-align:top}
.card p{color:#c9d1e3;font-size:14px;margin:12px 0}
.tag{display:inline-block;font-size:12px;border:1px solid #f59e0b;color:#f59e0b;border-radius:999px;padding:1px 8px;margin-bottom:8px}
.bars{list-style:none;margin:0;padding:0;font-size:13px}.bars li{display:grid;grid-template-columns:1fr 90px 28px;gap:8px;align-items:center;margin:5px 0;color:var(--dim)}
.bars span{white-space:nowrap;overflow:hidden;text-overflow:ellipsis}.bars em{height:7px;border-radius:4px;background:#2b3245;overflow:hidden;display:block}
.bars em i{display:block;height:100%;background:var(--g)}.bars b{color:var(--text);text-align:right}
.bars small{grid-column:1/-1;color:var(--dim);margin:-2px 0 4px}
.wall{display:flex;flex-wrap:wrap;gap:6px}.wall img{border-radius:50%;display:block}
.days{list-style:none;padding:0}.days li{padding:12px 0;border-bottom:1px solid var(--line);display:flex;gap:16px;flex-wrap:wrap}.days span{color:var(--dim)}
.pager{display:flex;justify-content:space-between;margin:24px 0}
pre{background:var(--panel);border:1px solid var(--line);border-radius:10px;padding:12px;overflow:auto;font-size:13px}
footer{color:var(--dim);font-size:14px;text-align:center;padding:40px 24px;border-top:1px solid var(--line);margin-top:48px}
"""


def page(title, body, base):
    return (
        '<!doctype html><html lang="en"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        f'<title>{esc(title)}</title><meta name="description" content="{esc(TAGLINE)}">'
        f'<style>{CSS}</style></head><body>'
        f'<nav><a href="{base}./"><b>🔦 Developer Spotlight</b></a><span></span>'
        f'<a href="{base}./">Today</a><a href="{base}days/">Every day</a>'
        f'<a href="{REPO_URL}#-join">Join</a><a href="{REPO_URL}">GitHub</a></nav>'
        f'<main>{body}</main>'
        '<footer>Verdicts are AI-written entertainment about a README, not statements of fact about a person.<br>'
        f'Open source: <a href="{REPO_URL}">{esc(REPO)}</a></footer></body></html>')


def card(rec, base, reasons=False, shot=None):
    l = esc(rec["login"])
    head = (f'<div class="top"><img src="{avatar(l, 96)}" width="48" height="48" alt="" loading="lazy"><div>'
            f'<b>{esc(rec.get("emoji", "🤐"))} {esc(rec.get("title", "The Unjudgeable"))}</b><span>@{l}</span></div>')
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


USER_JS = """
const u=(new URLSearchParams(location.search).get('u')||'').toLowerCase();
const root=document.getElementById('user');
const el=(tag,text,cls)=>{const e=document.createElement(tag);if(text!=null)e.textContent=text;if(cls)e.className=cls;return e};
function show(rec){
  const c=el('div',null,'card');const top=el('div',null,'top');const d=el('div');
  d.append(el('b',(rec.emoji||'')+' '+(rec.title||'The AI declined to judge this day')),el('span',rec.date));
  top.append(d);if(!rec.declined)top.append(el('div',rec.overall,'score'));c.append(top);
  if(rec.declined)return c;
  c.append(el('p',rec.verdict));
  if(rec.injection)c.append(el('span','prompt injection attempt detected','tag'));
  const ul=el('ul',null,'bars');
  for(const s of rec.scores){const li=el('li');const em=el('em');const i=el('i');i.style.width=s.s+'%';em.append(i);
    li.append(el('span',s.e+' '+s.f),em,el('b',s.s),el('small',s.r));ul.append(li)}
  c.append(ul);return c}
if(!/^[a-z0-9][a-z0-9-]{0,38}$/.test(u)){root.textContent='No developer given.'}
else fetch('../api/u/'+u.slice(0,2)+'/'+u+'.json').then(r=>{if(!r.ok)throw 0;return r.json()}).then(d=>{
  document.title='@'+u+' · Developer Spotlight';root.textContent='';
  const top=el('div',null,'top');const img=el('img');img.src='https://github.com/'+u+'.png?size=160';img.width=80;img.height=80;img.alt='';
  const t=el('div');const h=el('h1',d.name||u);h.style.margin='0';const a=el('a','@'+u);a.href='https://github.com/'+u;t.append(h,a);top.append(img,t);root.append(top);
  if(d.active_until)root.append(el('p',new Date(d.active_until)>new Date()?'In the daily round until '+d.active_until.slice(0,10)+'.':'Not in the daily round. Raise the number in your profile file to come back.','sub'));
  root.append(el('h2','Put this in your profile README'));
  const s=SITE;root.append(el('pre','[![Developer Spotlight]('+s+'/badge/'+u+'.svg)]('+s+'/u/?u='+u+')\\n[![Developer Spotlight]('+s+'/card/'+u+'.svg)]('+s+'/u/?u='+u+')'));
  root.append(el('h2','Verdicts'));const g=el('div',null,'cards');for(const r of d.history)g.append(show(r));root.append(g);
}).catch(()=>{root.textContent='@'+u+' has no verdict yet. New members are judged within the hour.'});
"""


def site(data, out, today):
    data, out = Path(data), Path(out)
    index, days, factors = load(data)
    shots = load_shots(data)
    shutil.rmtree(out, ignore_errors=True)
    for sub in ("days", "u", "badge", "card", "api"):
        (out / sub).mkdir(parents=True, exist_ok=True)
    (out / ".nojekyll").write_text("")

    # Home: the latest day that has verdicts.
    latest = today if days.get(today) else next((d for d in days if days[d]), today)
    recs = days.get(latest, [])
    members = members_recent_first(index)
    body = [
        f'<div class="hero"><h1>Developer Spotlight</h1><p>{esc(TAGLINE)} New categories every day, invented by the AI.</p>'
        f'<a class="btn" href="{REPO_URL}#-join">Get judged</a>'
        f'<div class="stats"><div><b>{len(index)}</b>developers</div><div><b>{sum(len(v) for v in days.values())}</b>verdicts</div>'
        f'<div><b>{len(days)}</b>days</div></div></div>',
        f'<h2>Categories of {latest}</h2><p class="sub">Invented by the AI that morning'
        + (f': {esc(factors[latest]["theme"])}' if factors.get(latest, {}).get("theme") else "") + '.</p>',
        factors_html(factors.get(latest, {})),
    ]
    picks = featured(recs, latest, 10)
    if picks:
        wins = winners(recs, factors.get(latest, {}))
        if wins:
            body.append('<h2>Category winners</h2><p class="sub">Highest score in each category of the day. Scores only compare within one day.</p><table class="win">'
                        + "".join(f'<tr><td>{esc(f["emoji"])} <b>{esc(f["name"])}</b></td><td><a href="u/?u={esc(r["login"])}">@{esc(r["login"])}</a></td>'
                                  f'<td><b>{sc["s"]}</b></td><td>{esc(sc["r"])}</td></tr>' for f, r, sc in wins) + "</table>")
        body.append('<h2>Spotlight</h2><p class="sub">A pseudo-random pick, reproducible from the date. Not a ranking.</p>'
                    '<div class="cards">' + "".join(card(r, "", shot=shot_url(shots, r["login"])) for r in picks) + "</div>")
        body.append(f'<h2>All verdicts of {latest}</h2><p class="sub">{len(recs)} developers. '
                    f'<a href="days/{latest}.html">Permanent page with the reasons</a>.</p>'
                    '<div class="cards">' + "".join(card(r, "") for r in recs[:300]) + "</div>")
    else:
        body.append('<h2>Nobody has been judged yet</h2><p class="sub">Be the first.</p>')
    body.append(f'<h2 id="everyone">Everyone who joined</h2><p class="sub">{len(members)} developers.</p><div class="wall">'
                + "".join(f'<a href="u/?u={l}" title="@{l}"><img src="{avatar(l, 64)}" width="40" height="40" alt="{l}" loading="lazy"></a>'
                          for l in map(esc, members[:5000])) + "</div>")
    (out / "index.html").write_text(page("Developer Spotlight", "".join(body), ""), encoding="utf-8")

    # One permanent static page per day.
    dates = sorted(days)
    items = []
    for i, date in enumerate(dates):
        recs, fac = days[date], factors.get(date, {})
        prev = f'<a href="{dates[i - 1]}.html">← {dates[i - 1]}</a>' if i else "<span></span>"
        nxt = f'<a href="{dates[i + 1]}.html">{dates[i + 1]} →</a>' if i + 1 < len(dates) else "<span></span>"
        body = (f'<h1>{date}</h1><p class="sub">{len(recs)} developers judged'
                + (f' · {esc(fac["theme"])}' if fac.get("theme") else "")
                + (f' · model {esc(fac["model"])}' if fac.get("model") else "") + '</p>'
                + factors_html(fac) + '<h2>Verdicts</h2><div class="cards">'
                + "".join(card(r, "../", reasons=True) for r in recs)
                + f'</div><div class="pager">{prev}{nxt}</div>')
        (out / "days" / f"{date}.html").write_text(page(f"{date} · Developer Spotlight", body, "../"), encoding="utf-8")
        names = ", ".join(f["name"] for f in fac.get("factors", []))
        items.append(f'<li><a href="{date}.html"><b>{date}</b></a><span>{len(recs)} judged</span><span>{esc(names)}</span></li>')
    body = ('<h1>Every day</h1><p class="sub">Each day keeps its own permanent page.</p><ul class="days">'
            + "".join(reversed(items)) + "</ul>") if items else "<h1>Every day</h1><p class='sub'>No days yet.</p>"
    (out / "days" / "index.html").write_text(page("Every day · Developer Spotlight", body, "../"), encoding="utf-8")

    # Profile page: one static file that loads a member's JSON by name.
    body = f'<div id="user">Loading…</div><script>const SITE={json.dumps(SITE)};{USER_JS}</script>'
    (out / "u" / "index.html").write_text(page("Developer Spotlight", body, "../"), encoding="utf-8")
    if (data / "users").exists():
        shutil.copytree(data / "users", out / "api" / "u", dirs_exist_ok=True)

    # A badge for every member, a card for everyone with a verdict.
    last = {}
    for date in dates:
        for r in days[date]:
            if not r.get("declined"):
                last[r["login"]] = r
    for login, entry in index.items():
        (out / "badge" / f"{login}.svg").write_text(badge_svg(entry), encoding="utf-8")
        if login in last:
            (out / "card" / f"{login}.svg").write_text(card_svg(login, last[login]), encoding="utf-8")

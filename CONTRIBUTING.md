# Contributing

## Joining, re-entering, leaving

Easiest way to join, with no git and no terminal (works on a phone):

1. Open [this prefilled new-file page](https://github.com/OpenSourceAds/developer-spotlight/new/main/profiles?filename=YOUR-USERNAME.json&value=%7B%22v%22%3A%201%7D).
2. In the file name, replace `YOUR-USERNAME` with your GitHub username, lowercase.
3. Press **Commit changes…**, then **Propose changes**, then **Create pull request**. GitHub forks the repo for you.
4. A bot merges it within about 5 minutes.

Joining, re-entering and leaving are all a pull request that touches one file: `profiles/<your-username>.json`
(lowercase). A bot merges it without a human when it is valid.

| You want to | Do this |
|---|---|
| Join | Create the file with `{"v": 1}` |
| Be judged on a changed README, or come back after 7 days | Raise the number: `{"v": 2}` |
| Leave | Delete the file |

The bot rejects a pull request that touches anyone else's file or anything
outside `profiles/`. Nobody can add you but you.

## Changing the code

Pull requests that touch anything outside `profiles/` are reviewed by a human.

```bash
python -m unittest discover -s tests     # tests, no network, no key
python -m judge run --mock               # full local run with a fake AI
```

The mock run writes `data/`, `_site/` and `README.md`. Open `_site/index.html`
to look at the result. Do not commit a `README.md` produced by a mock run.

There are no dependencies beyond Python 3.12.

### Layout

| Path | What it is |
|---|---|
| `profiles/` | One tiny file per member. The only thing members edit. |
| `prompts/factors.md` | How the AI is asked to invent each day's categories |
| `prompts/judge.md` | How the AI is asked to judge a profile |
| `judge/pipeline.py` | Sync members, get today's categories, judge |
| `judge/ai.py` | The two Gemini calls |
| `judge/github.py` | Fetches README, bio and avatar |
| `judge/render.py` | README, Pages site, badges (with daily rank), cards |
| `judge/notify.py` | Daily issue that @mentions the previous day's top 10 |
| `judge/shots.py` | Screenshots of featured profile READMEs |
| `.github/workflows/judge.yml` | Every 5 minutes: merge join requests, judge, save, publish |

Results live on the `data` branch, so the main branch stays small.

### Rules for changes

- There is no hand-written list of categories, and none may be added. The AI
  invents them daily.
- Stars, followers and other popularity numbers must never reach a score.
- `judge.yml` must never check out or run pull request code. It holds write access and the key.
- Text from profiles and from the model is untrusted. Escape it wherever it is
  written out (`esc` and `mdesc` in `render.py`).
- Bump `PROMPT_VERSION` in `judge/__init__.py` when you change a prompt.

## Running your own copy

1. Fork the repository, or use it as a template.
2. Create a Gemini API key at <https://aistudio.google.com/> and add it under
   **Settings → Secrets and variables → Actions** as the secret `GEMINI_API_KEY`.
3. Under **Settings → Pages**, set **Source** to **GitHub Actions**.
4. Under **Settings → Actions → General**, set **Workflow permissions** to
   **Read and write**.
5. Run the **judge** workflow once from the Actions tab.

Optional: use Qwen (Alibaba Cloud Model Studio) instead of Gemini by adding the secret `DASHSCOPE_API_KEY` and the
variables `QWEN_BASE_URL` (the OpenAI-compatible URL of your region, ending in `/compatible-mode/v1`) and
optionally `QWEN_MODEL` (default `qwen3.7-flash`). Remove `QWEN_BASE_URL` to go back to Gemini.

Optional repository variables: `GEMINI_MODEL`, `MAX_EVALS_PER_DAY` (default
2000), `MAX_EVALS_PER_RUN` (default 500), `MAX_README_DEVS` (default 1000),
`SITE_URL` (for a custom domain).

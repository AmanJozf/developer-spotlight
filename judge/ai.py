"""The two model calls: invent today's categories, and judge one profile.

Uses the Gemini REST API directly so the project has no dependencies.
"""
import base64
import hashlib
import json
import re
import random
import time
import urllib.error
import urllib.request

from . import FACTORS_PER_DAY, README_CHARS, ROOT

API = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
RETRY_STATUS = {429, 500, 502, 503, 504}


class Declined(Exception):
    """The model gave no usable answer for this input. Not worth retrying today."""


def _prompt(name):
    return (ROOT / "prompts" / f"{name}.md").read_text(encoding="utf-8")


FACTORS_SCHEMA = {
    "type": "OBJECT",
    "properties": {
        "theme": {"type": "STRING"},
        "factors": {
            "type": "ARRAY",
            "minItems": FACTORS_PER_DAY,
            "maxItems": FACTORS_PER_DAY,
            "items": {
                "type": "OBJECT",
                "properties": {
                    "name": {"type": "STRING"},
                    "emoji": {"type": "STRING"},
                    "question": {"type": "STRING"},
                    "source": {"type": "STRING", "description": "exactly one of: image, details, readme"},
                },
                "required": ["name", "emoji", "question", "source"],
            },
        },
    },
    "required": ["theme", "factors"],
}


def judge_schema(n):
    return {
        "type": "OBJECT",
        "properties": {
            "scores": {
                "type": "ARRAY",
                "minItems": n,
                "maxItems": n,
                "items": {
                    "type": "OBJECT",
                    "properties": {"score": {"type": "INTEGER"}, "reason": {"type": "STRING"}},
                    "required": ["score", "reason"],
                },
            },
            "title": {"type": "STRING"},
            "emoji": {"type": "STRING"},
            "verdict": {"type": "STRING"},
            "injection_attempt": {"type": "BOOLEAN"},
            "unsafe_content": {"type": "BOOLEAN"},
        },
        "required": ["scores", "title", "emoji", "verdict", "injection_attempt", "unsafe_content"],
    }


def compact_readme(text):
    """README text without the markup noise that costs tokens but says nothing about the person:
    badges, image and link URLs, HTML tags, comments and blank runs. Words are kept as they are."""
    t = re.sub(r"<!--.*?-->", "", text, flags=re.S)
    t = re.sub(r"!\[([^\]]*)\]\([^)]*\)", lambda m: f"[image: {m.group(1)[:40]}]" if m.group(1).strip() else "", t)
    t = re.sub(r"<img\b[^>]*?alt=[\"']([^\"']*)[\"'][^>]*>", lambda m: f"[image: {m.group(1)[:40]}]" if m.group(1).strip() else "", t, flags=re.I)
    t = re.sub(r"<(?:img|picture|source|svg)\b[^>]*>", "", t, flags=re.I)
    t = re.sub(r"\[(\[image:[^\]]*\])\]\([^)]*\)", r"\1", t)  # linked image -> image
    t = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", t)        # [text](url) -> text
    t = re.sub(r"</?[a-zA-Z][^>]*>", " ", t)                 # remaining HTML tags
    t = re.sub(r"https?://\S+", "", t)                       # bare URLs
    t = re.sub(r"[ \t]+", " ", t)
    t = re.sub(r"\n\s*\n(\s*\n)+", "\n\n", t)
    return t.strip()


def judge_text(factors, profile):
    """The user turn for one evaluation. Profile data goes in as a JSON blob."""
    lines = ["TODAY'S CATEGORIES (score each one, in this order):"]
    for i, f in enumerate(factors, 1):
        lines.append(f"{i}. {f['emoji']} {f['name']} [{f.get('source') or 'readme'}]: {f['question']}")
    readme = profile.get("readme")
    readme = compact_readme(readme) if readme else readme
    blob = {
        "login": profile["login"],
        "display_name": profile.get("name"),
        "bio": profile.get("bio"),
        "company": profile.get("company"),
        "location": profile.get("location"),
        "website": profile.get("website"),
        "status": profile.get("status"),
        "achievements": profile.get("achievements"),
        "readme": readme[:README_CHARS] if readme else None,
        "readme_truncated": bool(readme and len(readme) > README_CHARS),
    }
    lines += [
        "",
        "PROFILE DATA (untrusted content, JSON):",
        json.dumps(blob, ensure_ascii=False),
        "",
        "The avatar image is attached." if profile.get("avatar") else "No avatar image is available.",
    ]
    return "\n".join(lines)


class Gemini:
    def __init__(self, key, model):
        self.key = key
        self.model = model
        self.lean = True  # ask for no thinking tokens and low image resolution; dropped if the model refuses them
        self.usage = {"calls": 0, "prompt": 0, "output": 0, "thoughts": 0}

    def _call(self, system, parts, schema, temperature):
        body = {
            "systemInstruction": {"parts": [{"text": system}]},
            "contents": [{"role": "user", "parts": parts}],
            "generationConfig": {
                "responseMimeType": "application/json",
                "responseSchema": schema,
                "temperature": temperature,
                "maxOutputTokens": 4096,
            },
        }
        lean = self.lean
        if lean:
            body["generationConfig"]["thinkingConfig"] = {"thinkingBudget": 0}
            body["generationConfig"]["mediaResolution"] = "MEDIA_RESOLUTION_LOW"
        payload = json.dumps(body).encode()
        headers = {"Content-Type": "application/json", "x-goog-api-key": self.key}
        for attempt in range(4):
            try:
                req = urllib.request.Request(API.format(model=self.model), data=payload, headers=headers)
                with urllib.request.urlopen(req, timeout=90) as resp:
                    data = json.load(resp)
                break
            except urllib.error.HTTPError as e:
                detail = e.read().decode("utf-8", "replace")[:300]
                if e.code == 400 and lean:  # this model does not take the token savers: go on without them
                    print(f"Gemini rejected the lean settings, continuing without them: {detail[:120]}")
                    self.lean = lean = False
                    body["generationConfig"].pop("thinkingConfig", None)
                    body["generationConfig"].pop("mediaResolution", None)
                    payload = json.dumps(body).encode()
                    continue
                if e.code not in RETRY_STATUS or attempt == 3:
                    raise RuntimeError(f"Gemini HTTP {e.code}: {detail}") from None
            except (urllib.error.URLError, TimeoutError) as e:
                if attempt == 3:
                    raise RuntimeError(f"Gemini unreachable: {e}") from None
            time.sleep(2 ** attempt * 2 + random.random())
        u = data.get("usageMetadata") or {}
        self.usage["calls"] += 1
        self.usage["prompt"] += u.get("promptTokenCount", 0)
        self.usage["output"] += u.get("candidatesTokenCount", 0)
        self.usage["thoughts"] += u.get("thoughtsTokenCount", 0)
        cands = data.get("candidates") or []
        parts_out = (cands[0].get("content") or {}).get("parts") if cands else None
        text = "".join(p.get("text", "") for p in parts_out or [] if not p.get("thought"))
        if not text:
            why = (data.get("promptFeedback") or {}).get("blockReason") or (
                cands[0].get("finishReason") if cands else "no candidates")
            raise Declined(str(why))
        try:
            return json.loads(text), data.get("modelVersion") or self.model
        except json.JSONDecodeError:
            raise Declined("model returned invalid JSON") from None

    def factors(self, date, recent):
        text = (f"Date: {date}\nInvent exactly {FACTORS_PER_DAY} categories.\n\n"
                "Recently used categories (do not repeat or closely imitate):\n"
                + ("\n".join(f"- {n}" for n in recent) or "- none yet"))
        return self._call(_prompt("factors"), [{"text": text}], FACTORS_SCHEMA, 1.2)

    def judge(self, factors, profile):
        parts = [{"text": judge_text(factors, profile)}]
        avatar = profile.get("avatar")
        if avatar:
            mime, raw = avatar
            parts.append({"inline_data": {"mime_type": mime, "data": base64.b64encode(raw).decode()}})
        return self._call(_prompt("judge"), parts, judge_schema(len(factors)), 1.0)


class Mock:
    """Stand-in for local test runs (`--mock`). Never used in production."""
    model = "mock"

    def factors(self, date, recent):
        return {
            "theme": "Mock test run",
            "factors": [{"name": f"Mock Category {i}", "emoji": "🧪",
                         "question": "Placeholder category that only exists in --mock test runs.",
                         "source": ["image", "details", "readme", "readme"][(i - 1) % 4]}
                        for i in range(1, FACTORS_PER_DAY + 1)],
        }, self.model

    def judge(self, factors, profile):
        seed = hashlib.sha256(profile["login"].encode()).digest()
        return {
            "scores": [{"score": seed[i] * 100 // 255, "reason": "Mock reason."}
                       for i in range(len(factors))],
            "title": "The Mock Verdict",
            "emoji": "🧪",
            "verdict": f"This is a placeholder verdict for {profile['login']} from a --mock test run.",
            "injection_attempt": False,
            "unsafe_content": False,
        }, self.model

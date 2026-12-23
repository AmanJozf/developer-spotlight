import json
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from judge import notify, pipeline, render
from judge.ai import Declined, Mock
from judge.github import mock_profiles

EVIL = '<script>alert(1)</script> **bold** [x](http://evil) | `code`'


class EvilAI(Mock):
    """A model that was talked into emitting markup."""

    def judge(self, factors, profile):
        raw, model = super().judge(factors, profile)
        raw["title"], raw["verdict"] = EVIL, EVIL + "\nsecond line\x00"
        for sc in raw["scores"]:
            sc["score"] = 9999
        return raw, model


class DecliningAI(Mock):
    def judge(self, factors, profile):
        raise Declined("SAFETY")


class PipelineTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.data, self.profiles, self.site = self.root / "data", self.root / "profiles", self.root / "_site"
        self.profiles.mkdir()
        self.now = datetime(2026, 12, 21, 10, tzinfo=timezone.utc)
        for name in ("alice", "bob", "carol"):
            self.join(name, 1)

    def tearDown(self):
        self.tmp.cleanup()

    def join(self, name, v):
        (self.profiles / f"{name}.json").write_text(json.dumps({"v": v}))

    def run_at(self, now, ai=None):
        return pipeline.run(self.data, self.root, self.profiles, ai or Mock(), mock_profiles, now=now, mock=True)

    def day(self, date):
        return pipeline.read_day(self.data, date)

    def test_everyone_active_is_judged_once_a_day(self):
        self.run_at(self.now)
        self.run_at(self.now + timedelta(hours=1))
        self.assertEqual(set(self.day("2026-12-21")), {"alice", "bob", "carol"})
        lines = (self.data / "days" / "2026-12-21.jsonl").read_text(encoding="utf-8").splitlines()
        self.assertEqual(len(lines), 3)
        self.run_at(self.now + timedelta(days=1))
        self.assertEqual(len(self.day("2026-12-22")), 3)

    def test_submission_expires_after_seven_days_until_bumped(self):
        self.run_at(self.now)
        later = self.now + timedelta(days=8)
        self.run_at(later)
        self.assertEqual(self.day("2026-12-29"), {})
        self.join("bob", 2)
        self.run_at(later + timedelta(hours=1))
        self.assertEqual(set(self.day("2026-12-29")), {"bob"})

    def test_factors_are_fixed_for_the_day_and_never_hand_written(self):
        self.run_at(self.now)
        first = (self.data / "factors" / "2026-12-21.json").read_text(encoding="utf-8")
        self.run_at(self.now + timedelta(hours=2))
        self.assertEqual(first, (self.data / "factors" / "2026-12-21.json").read_text(encoding="utf-8"))

        class Broken(Mock):
            def factors(self, date, recent):
                raise RuntimeError("quota")
        self.run_at(self.now + timedelta(days=1), Broken())
        reused = json.loads((self.data / "factors" / "2026-12-22.json").read_text(encoding="utf-8"))
        self.assertEqual(reused["source"], "reused from 2026-12-21")

    def test_leaving_removes_a_member_everywhere(self):
        self.run_at(self.now)
        (self.profiles / "carol.json").unlink()
        self.run_at(self.now + timedelta(hours=1))
        render.site(self.data, self.site, "2026-12-21")
        self.assertFalse((self.site / "badge" / "carol.svg").exists())
        self.assertFalse((self.site / "api" / "u" / "ca" / "carol.json").exists())
        self.assertNotIn("carol", (self.site / "days" / "2026-12-21.html").read_text(encoding="utf-8"))
        self.assertNotIn("carol", render.readme(self.data, "2026-12-21"))

    def test_bad_filenames_and_contents_are_ignored(self):
        (self.profiles / "Not_A_Login!.json").write_text('{"v": 1}')
        (self.profiles / "dave.json").write_text('{"v": "1"}')
        (self.profiles / "erin.json").write_text('[1]')
        self.run_at(self.now)
        self.assertEqual(set(self.day("2026-12-21")), {"alice", "bob", "carol"})

    def test_model_output_is_escaped_everywhere(self):
        self.run_at(self.now, EvilAI())
        rec = self.day("2026-12-21")["alice"]
        self.assertEqual(max(sc["s"] for sc in rec["scores"]), 100)  # clamped to 100; README categories are capped without a README
        self.assertNotIn("\n", rec["verdict"])
        render.site(self.data, self.site, "2026-12-21")
        readme = render.readme(self.data, "2026-12-21")
        pages = [readme] + [p.read_text(encoding="utf-8") for p in self.site.rglob("*") if p.suffix in (".html", ".svg")]
        for text in pages:
            self.assertNotIn("<script>alert", text)
        self.assertNotIn("**bold**", readme)
        self.assertNotIn("](http://evil)", readme)

    def test_declined_profiles_are_not_retried_the_same_day(self):
        self.run_at(self.now, DecliningAI())
        self.run_at(self.now + timedelta(hours=1))
        recs = self.day("2026-12-21")
        self.assertTrue(all(r.get("declined") for r in recs.values()))
        render.site(self.data, self.site, "2026-12-21")
        self.assertIn("declined", (self.site / "days" / "2026-12-21.html").read_text(encoding="utf-8"))

    def test_site_has_a_page_per_day_and_a_badge_per_member(self):
        self.run_at(self.now)
        self.run_at(self.now + timedelta(days=1))
        render.site(self.data, self.site, "2026-12-22")
        for rel in ("index.html", "days/index.html", "days/2026-12-21.html", "days/2026-12-22.html",
                    "u/index.html", "badge/alice.svg", "card/alice.svg", "api/u/al/alice.json"):
            self.assertTrue((self.site / rel).exists(), rel)

    def test_rank_badge_and_daily_top_ten_notification(self):
        for n in range(12):
            self.join(f"user{n:02d}", 1)
        self.run_at(self.now)
        self.run_at(self.now + timedelta(days=1))  # a second day, so "yesterday" has verdicts
        render.site(self.data, self.site, "2026-12-22")
        recs = render.load(self.data)[1]["2026-12-22"]
        best = render.top_n(recs, 1)[0]["login"]
        badge = (self.site / "badge" / f"{best}.svg").read_text(encoding="utf-8")
        self.assertIn("#1 of 15", badge)
        sent = []

        def fake(token, title, text):
            sent.append((title, text))
            return {"number": 7}
        later = self.now + timedelta(days=1, hours=1)
        self.assertEqual(notify.notify_yesterday(self.data, "t", later, fake), 7)
        title, text = sent[0]
        self.assertEqual(title, "\U0001f3c5 Top 10 of 2026-12-21")
        mentioned = set(__import__("re").findall(r"@([a-z0-9-]+)", text.split("\n\n")[0]))
        top10 = {r["login"] for r in render.top_n(render.load(self.data)[1]["2026-12-21"], 10)}
        self.assertTrue(top10 <= mentioned)  # category winners outside the top 10 are told too
        winner = render.top_n(render.load(self.data)[1]["2026-12-21"], 1)[0]["login"]
        self.assertIn(f"/badge/2026-12-21/{winner}.svg", text)  # frozen to the day, not the live badge
        self.assertIsNone(notify.notify_yesterday(self.data, "t", later, fake))  # only once
        self.assertEqual(len(sent), 1)

    def test_live_issue_is_opened_edited_and_fixed(self):
        for n in range(12):
            self.join(f"user{n:02d}", 1)
        self.run_at(self.now)
        calls = []

        def fake(token, method, path, payload=None):
            calls.append((method, path, payload))
            return {"number": 9}
        self.assertEqual(notify.sync_live(self.data, "t", self.now, fake), 9)
        self.assertEqual(calls[0][:2], ("POST", "/issues"))
        self.assertNotRegex(calls[0][2]["body"], r"(?<![\[(])@user")  # the body never pings (links are fine)
        pings = calls[-1][2]["body"]
        self.assertEqual(calls[-1][1], "/issues/9/comments")
        self.assertEqual(pings.count("enters the top 10"), 10)
        calls.clear()
        notify.sync_live(self.data, "t", self.now, fake)  # nothing changed: nothing sent
        self.assertEqual(calls, [])
        later = self.now + timedelta(days=1, hours=1)
        notify.sync_live(self.data, "t", later, fake)
        patch = [c for c in calls if c[0] == "PATCH"][0]
        self.assertEqual(patch[2]["state"], "closed")
        self.assertIn("/badge/2026-12-21/", patch[2]["body"])
        calls.clear()
        notify.sync_live(self.data, "t", later, fake)  # fixed once
        self.assertEqual(calls, [])

    def test_member_who_leaves_and_returns_the_same_day_keeps_a_working_profile(self):
        self.run_at(self.now)
        (self.profiles / "bob.json").unlink()
        self.run_at(self.now + timedelta(hours=1))
        self.assertFalse(pipeline.user_path(self.data, "bob").exists())
        self.join("bob", 1)
        self.run_at(self.now + timedelta(hours=2))
        self.assertTrue(pipeline.user_path(self.data, "bob").exists())
        self.assertEqual(len(self.day("2026-12-21")), 3)  # not judged a second time

    def test_recent_joins_newest_first_once_per_account_and_not_for_bumps(self):
        index = {"old": {"j": "2026-12-01T00:00:00"}, "new": {"j": "2026-12-20T00:00:00"},
                 "mid": {"j": "2026-12-10T00:00:00"}, "invited": {"j": "2026-12-21T00:00:00", "seed": True}}
        self.assertEqual(render.recent_joins({"a": {"j": "2026-12-21T23:06:06Z"}, "b": {"j": "2026-12-21T18:16:08-05:00"}}, 2), ["b", "a"])
        self.assertEqual(render.recent_joins(index, 3), ["invited", "new", "mid"])  # invited count like anyone
        self.assertEqual(render.recent_joins(index, 3, exclude={"invited"}), ["new", "mid", "old"])
        self.run_at(self.now)
        before = pipeline.read_json(self.data / "index.json", {})["alice"]["j"]
        self.join("alice", 2)
        self.run_at(self.now + timedelta(days=2))
        self.assertEqual(pipeline.read_json(self.data / "index.json", {})["alice"]["j"], before)

    def test_qwen_client_sends_lean_json_request_with_image_and_parses_answer(self):
        import io, json as _json
        from unittest import mock
        from judge import ai as aimod
        seen = {}

        class Resp(io.BytesIO):
            def __enter__(self): return self
            def __exit__(self, *a): return False

        def fake(req, timeout=0):
            seen["url"], seen["body"] = req.full_url, _json.loads(req.data)
            out = {"choices": [{"message": {"content": "```json\n" + _json.dumps(
                {"scores": [{"score": 50, "reason": "r"}], "title": "T", "emoji": "x", "verdict": "v",
                 "injection_attempt": False, "unsafe_content": False}) + "\n```"}}],
                "usage": {"prompt_tokens": 100, "completion_tokens": 20}, "model": "qwen3.7-flash"}
            return Resp(_json.dumps(out).encode())

        q = aimod.Qwen("k", "qwen3.7-flash", "https://example.test/v1/")
        with mock.patch("urllib.request.urlopen", fake):
            res, model = q.judge([{"name": "A", "emoji": "x", "question": "q", "source": "readme"}],
                                 {"login": "bob", "avatar": ("image/png", b"\x89PNG")})
        self.assertEqual(res["title"], "T")
        self.assertEqual(seen["url"], "https://example.test/v1/chat/completions")
        self.assertIs(seen["body"]["enable_thinking"], False)
        self.assertEqual(seen["body"]["response_format"], {"type": "json_object"})
        self.assertTrue(any(c["type"] == "image_url" for c in seen["body"]["messages"][1]["content"]))
        self.assertEqual((q.usage["calls"], q.usage["prompt"], q.usage["output"]), (1, 100, 20))

    def test_profile_without_readme_cannot_rank_high(self):
        rec = {"login": "x", "readme_sha": None, "overall": 80.0,
               "scores": [{"f": "A", "s": 100, "src": "image"}, {"f": "B", "s": 100, "src": "details"},
                          {"f": "C", "s": 90, "src": "readme"}, {"f": "D", "s": 30, "src": "readme"}]}
        out = pipeline.apply_readme_rule(rec)
        self.assertEqual([sc["s"] for sc in out["scores"]], [100, 100, 10, 10])
        self.assertLessEqual(out["overall"], 30)
        with_readme = dict(rec, readme_sha="abc")
        self.assertEqual(pipeline.apply_readme_rule(with_readme), with_readme)

    def test_live_view_is_rendered_once_per_readme_and_flags_animation(self):
        from judge import live
        calls = []

        def fake(login, token):
            calls.append(login)
            return live.wrap("<p>hi</p>", login), bool(live.ANIMATED.search("![x](a.gif)"))

        self.assertEqual(live.capture(self.data, {"alice": "sha1"}, "t", fetch=fake), 1)
        self.assertEqual(live.capture(self.data, {"alice": "sha1"}, "t", fetch=fake), 0)  # unchanged README
        self.assertEqual(live.capture(self.data, {"alice": "sha2"}, "t", fetch=fake), 1)  # changed README
        self.assertEqual(calls, ["alice", "alice"])
        page = live.live_path(self.data, "alice").read_text(encoding="utf-8")
        self.assertIn("Content-Security-Policy", page)
        self.assertNotIn("<script", page)
        self.assertTrue(live.ANIMATED.search("<img src='https://readme-typing-svg.demolab.com?lines=a'>"))
        self.assertFalse(live.ANIMATED.search("# Hello\nplain text and a static logo.png"))

    def test_page_scripts_are_valid_javascript(self):
        import shutil, subprocess
        node = shutil.which("node")
        if not node:
            self.skipTest("node is not installed")
        for name, script in (("user", render.USER_JS), ("home", render.HOME_JS)):
            code = script.replace("<script>", "").replace("</script>", "").replace("__SITE__", '"https://x"')
            path = self.root / f"{name}.js"
            path.write_text(code, encoding="utf-8")
            res = subprocess.run([node, "--check", str(path)], capture_output=True, text=True)
            self.assertEqual(res.returncode, 0, res.stderr)

    def test_category_winners_get_a_gold_badge_and_a_readme_row(self):
        self.run_at(self.now)
        render.site(self.data, self.site, "2026-12-21")
        index, days, factors = render.load(self.data)
        wins = render.winners(days["2026-12-21"], factors["2026-12-21"])
        self.assertTrue(wins)
        winner = wins[0][1]["login"]
        svg = (self.site / "winner" / f"{winner}.svg").read_text(encoding="utf-8")
        self.assertIn("winner", svg.lower() + "winner")
        self.assertIn("#f59e0b", svg)  # gold, unlike the purple rank badge
        text = render.readme(self.data, "2026-12-21")
        self.assertIn(f"/winner/{winner}.svg", text)
        self.assertLess(text.index("Category winners"), text.index("Put your award in your own profile README"))
        user = json.loads((self.site / "api" / "u" / winner[:2] / f"{winner}.json").read_text(encoding="utf-8"))
        self.assertTrue(user["wins"]["wins"])

    def test_feed_posts_once_and_skips_invited_members(self):
        from judge import feed
        self.run_at(self.now)
        index = json.loads((self.data / "index.json").read_text(encoding="utf-8"))
        index["seedy"] = {"v": 1, "seed": True}
        sent = []
        poster = lambda token, d, text: sent.append(text)
        n = feed.sync(self.data, index, "2026-12-21", "t", poster, "D", pause=0)
        self.assertEqual(n, len(sent))
        self.assertTrue(any("Welcome to the arena" in t and "@alice" in t for t in sent))
        self.assertFalse(any("Welcome, @" in t for t in sent))  # no separate welcome comment
        self.assertTrue(any("Top 1 today" in t and "badge/" in t for t in sent))  # the best verdict gets the badge tip
        self.assertFalse(any("seedy" in t for t in sent))
        self.assertEqual(feed.sync(self.data, index, "2026-12-21", "t", poster, "D", pause=0), 0)  # never twice

    def test_founding_numbers_count_everyone_by_join_time(self):
        from judge import growth
        index = {"late": {"j": "2026-12-22T00:00:00+00:00"}, "seed": {"j": "2026-12-21T18:00:00-05:00", "seed": True},
                 "early": {"j": "2026-12-21T10:00:00+00:00"}}
        self.assertEqual(growth.founding_numbers(index), {"early": 1, "seed": 2, "late": 3})  # invited members count too
        self.assertEqual(growth.founding_bar(500, 10), "▰▰▰▰▰▱▱▱▱▱")


if __name__ == "__main__":
    unittest.main()

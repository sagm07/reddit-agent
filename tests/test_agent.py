import json
import pathlib
import sys
import tempfile
import time
import unittest
import xml.etree.ElementTree as ET

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
import agent
import auto
import brain
import sources

CONFIG = agent.load_config(pathlib.Path("/no/such/file"))
LEAD = {"runs_business": True, "asking_for_help": True, "about_referral_program": True,
        "promoting_own_thing": False, "wants_to_earn_as_affiliate": False, "reason": "asks"}
quiet = lambda *args: None


def post(i, title="How do I track affiliate sales?", age_days=1):
    return {"id": f"t:{i}", "source": "Reddit", "title": title, "text": "We run a store.",
            "url": f"https://example.com/{i}", "created": time.time() - age_days * 86400}


def model(judgement=LEAD, reply="Start by giving each partner their own tracked link."):
    return lambda config, system, user, as_json: json.dumps(judgement) if as_json else reply


class AgentTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.out = pathlib.Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_lead_is_saved_once_with_disclosure(self):
        self.assertEqual(agent.run_once(CONFIG, self.out, [post(1)], model(), quiet), 1)
        self.assertEqual(agent.run_once(CONFIG, self.out, [post(1)], model(), quiet), 0)
        text = (self.out / "leads.md").read_text(encoding="utf-8")
        self.assertEqual(text.count("Disclosure: I work on Flurro"), 1)

    def test_promoters_are_not_leads(self):
        answer = dict(LEAD, promoting_own_thing="true")
        self.assertEqual(agent.run_once(CONFIG, self.out, [post(1)], model(answer), quiet), 0)

    def test_old_and_off_topic_posts_never_reach_the_model(self):
        def fail(*args):
            raise AssertionError("model called")
        posts = [post(1, age_days=40), dict(post(2, title="Sourdough help"), text="My bread is flat.")]
        self.assertEqual(agent.run_once(CONFIG, self.out, posts, fail, quiet), 0)

    def test_model_failure_is_retried_next_run(self):
        def down(*args):
            raise OSError("connection refused")
        self.assertEqual(agent.run_once(CONFIG, self.out, [post(1)], down, quiet), 0)
        self.assertEqual(agent.run_once(CONFIG, self.out, [post(1)], model(), quiet), 1)

    def test_incomplete_answer_is_an_error_not_a_no(self):
        with self.assertRaises(KeyError):
            brain.judge(CONFIG, post(1), model({"reason": "hm"}))

    def test_risky_draft_is_flagged(self):
        _, warnings = brain.draft(CONFIG, post(1), model(reply="I've used http://x.test for $5"))
        self.assertEqual(warnings, ["claims experience", "contains a link", "mentions a price"])

    def test_spreadsheet_formulas_are_neutralised(self):
        self.assertEqual(agent.safe_cell('=HYPERLINK("x")'), "'=HYPERLINK(\"x\")")

    def test_newest_lead_is_on_top(self):
        agent.run_once(CONFIG, self.out, [post(1, "First affiliate question")], model(), quiet)
        agent.run_once(CONFIG, self.out, [post(2, "Second affiliate question")], model(), quiet)
        text = (self.out / "leads.md").read_text(encoding="utf-8")
        self.assertLess(text.index("Second"), text.index("First"))

    def test_username_is_asked_once_and_kept_outside_the_repo(self):
        local = self.out / "local.json"
        config = agent.ask_username(CONFIG, local, lambda prompt: "u/example")
        self.assertIn("/u/example)", config["user_agent"])
        agent.ask_username(config, local, lambda prompt: self.fail("asked twice"))


class AutoTests(unittest.TestCase):
    def test_task_repeats_and_handles_awkward_paths(self):
        xml = auto.task_xml(r"C:\Py & Co\pythonw.exe", "/home/a b/agent.py", 3)
        root = ET.fromstring(xml.encode("utf-16"))
        space = {"t": "http://schemas.microsoft.com/windows/2004/02/mit/task"}
        self.assertEqual(root.find(".//t:Interval", space).text, "PT3H")
        self.assertEqual(root.find(".//t:Command", space).text, r"C:\Py & Co\pythonw.exe")
        self.assertEqual(root.find(".//t:Arguments", space).text, '"/home/a b/agent.py" run --auto')

    def test_model_server_is_started_only_when_needed(self):
        started, answers = [], iter([False, False, True])
        start = lambda command, **options: started.append(command)
        self.assertTrue(auto.ensure_model_server(CONFIG, lambda c: next(answers), start, quiet))
        self.assertEqual(started, [["ollama", "serve"]])
        self.assertTrue(auto.ensure_model_server(CONFIG, lambda c: True, lambda *a, **k: self.fail(), quiet))


class SourceTests(unittest.TestCase):
    FEED = (b'<feed xmlns="http://www.w3.org/2005/Atom"><entry><id>t3_a</id><title>T</title>'
            b'<content type="html">&lt;p&gt;Hello &amp;amp; bye&lt;/p&gt;</content>'
            b'<link href="https://example.com/a"/><published>2026-12-28T10:00:00+00:00</published></entry></feed>')

    def test_reddit_text_is_cleaned(self):
        self.assertEqual(sources.parse_reddit(self.FEED)[0]["text"], "Hello & bye")

    def test_reddit_falls_back_to_one_community_at_a_time(self):
        def get(url, agent_name):
            if "+" in url:
                raise OSError("404")
            return self.FEED
        posts = sources.fetch_reddit(CONFIG, get, quiet, quiet)
        self.assertEqual(len(posts), len(CONFIG["subreddits"]))

    def test_hiring_threads_are_skipped(self):
        hits = [{"objectID": "1", "created_at_i": 1, "story_title": "Ask HN: Who is hiring?", "comment_text": "x"},
                {"objectID": "2", "created_at_i": 1, "title": "Ask HN: referrals", "story_text": "<p>a &#x2F; b</p>"}]
        posts = sources.parse_hn(json.dumps({"hits": hits}))
        self.assertEqual([(p["id"], p["text"]) for p in posts], [("hn:2", "a / b")])


if __name__ == "__main__":
    unittest.main()

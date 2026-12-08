import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from orchestration.checks import Blocked, baseline_gate, candidate_gate, path_for, rubric, sha
from orchestration.loop import apply, build_loop, DemoAgent, show
from orchestration.providers import Paid, check_config, decode, usd
from orchestration.state import State

BASE = """---
name: test
---
# Fixture
## Required
Keep this intact.
See [reference](old.md).
"""
RULES = rubric('''{
  "keep": [{"id": "keep", "kind": "heading", "value": "Required"}],
  "improve": [{"id": "gain", "kind": "contains", "value": "reproducible validation evidence"}]
}''')
RESULT = BASE + "\nRecord reproducible validation evidence.\n"
ROOT = Path(__file__).resolve().parents[2]


class Fixture(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.root = Path(self.dir.name)
        self.file = self.root / "SKILL.md"
        self.file.write_bytes(BASE.encode())
        self.state = State(self.root / "state.db")
        self.addCleanup(self.state.db.close)

    def workflow(self, mode="mock", agent=None):
        return build_loop(self.state, lambda _: agent or DemoAgent(), mode, self.root,
                          "SKILL.md", "Add validation evidence", RULES, 2, "openai")

    def test_role_swap_and_candidate_bound(self):
        run, status = self.workflow()
        self.assertEqual(status, "staged")
        events = list(self.state.events(run))
        actual = [(e["data"]["writer"], e["data"]["reviewer"]) for e in events if e["kind"] == "round"]
        self.assertEqual(actual, [("openai", "claude"), ("claude", "openai")])
        self.assertIn("reproduce the check", show(self.state, run))
        self.assertEqual(self.file.read_bytes(), BASE.encode())
        with self.assertRaisesRegex(Blocked, "Mock"):
            apply(self.state, self.root, run, sha(self.state.staged(run)["result"]))

    def test_review_wrong_hash_rejected(self):
        class Mismatch(DemoAgent):
            def call(self, provider, prompt):
                r = super().call(provider, prompt)
                if prompt["role"] == "reviewer":
                    r["candidate_sha256"] = "0"*64
                return r

        run, status = self.workflow(agent=Mismatch())
        self.assertEqual(status, "no_candidate")
        self.assertIn("review_rejected", [e["kind"] for e in self.state.events(run)])

    def test_regression_never_reaches_reviewer(self):
        class Bad:
            def call(self, provider, prompt):
                assert prompt["role"] == "writer"
                return {"candidate": RESULT.replace("## Required", "## Deleted"), "lesson": "Untrusted"}
        self.assertEqual(self.workflow(agent=Bad())[1], "no_candidate")

    def test_live_simulation_apply_persists_memory_for_both_roles(self):
        run, status = self.workflow(mode="live")
        row = self.state.staged(run)
        self.assertEqual(status, "staged")
        self.assertEqual(self.state.lessons("live", "SKILL.md"), [])
        with self.assertRaises(Blocked):
            apply(self.state, self.root, run, "0"*64)
        apply(self.state, self.root, run, sha(row["result"]))
        self.assertEqual(self.file.read_bytes(), row["result"].encode())
        self.file.write_bytes(BASE.encode())  # different checkout revision in this fixture
        seen = []

        class Spy(DemoAgent):
            def call(self, provider, prompt):
                seen.append((provider, prompt["prior_verified_lessons"]))
                return super().call(provider, prompt)

        self.workflow(mode="live", agent=Spy())
        self.assertEqual({p for p, _ in seen}, {"openai", "claude"})
        self.assertTrue(all(lessons[0]["run"] == run for _, lessons in seen))
        self.assertEqual(self.state.lessons("mock", "SKILL.md"), [])
        self.assertEqual(self.state.lessons("live", "references/pro-mode/workflow.md"), [])

    def test_windows_checkout_preserves_crlf(self):
        self.file.write_bytes(BASE.replace("\n", "\r\n").encode())
        run, _ = self.workflow(mode="live")
        row = self.state.staged(run)
        apply(self.state, self.root, run, sha(row["result"]))
        self.assertEqual(self.file.read_bytes(), row["result"].replace("\n", "\r\n").encode())

    def test_stale_candidate_cannot_overwrite(self):
        run, _ = self.workflow(mode="live")
        self.file.write_bytes((BASE+"Manual change\n").encode())
        with self.assertRaisesRegex(Blocked, "Target changed"):
            apply(self.state, self.root, run, sha(self.state.staged(run)["result"]))
        self.assertIn(b"Manual change", self.file.read_bytes())

    def test_noop_baseline_stops(self):
        with self.assertRaisesRegex(Blocked, "No measurable"):
            baseline_gate(RESULT, RULES)

    def test_keyword_stuffing_hidden_in_code_or_comment_fails(self):
        for hidden in ("\n\x60\x60\x60md\nreproducible validation evidence\n\x60\x60\x60\n",
                       "\n<!-- reproducible validation evidence -->\n"):
            with self.assertRaisesRegex(Blocked, "Failed cases"):
                candidate_gate(BASE, BASE, BASE+hidden, RULES)

    def test_links_and_frontmatter_preserved(self):
        for candidate in (RESULT.replace("old.md", "new.md"), RESULT.replace("name: test", "name: edited")):
            with self.assertRaises(Blocked):
                candidate_gate(BASE, BASE, candidate, RULES)

    def test_target_allowlist_blocks_traversal(self):
        for name in ("../SKILL.md", "scripts/fal-batch.mjs", ".github/workflows/test.yml"):
            with self.assertRaises(Blocked):
                path_for(self.root, name)

    @unittest.skipIf(os.name == "nt", "Windows symlink privileges vary")
    def test_symlink_refused(self):
        self.file.unlink()
        self.file.symlink_to(self.root/"elsewhere")
        with self.assertRaises(Blocked):
            path_for(self.root, "SKILL.md")

    def test_actual_cli_mock_and_live_without_consent(self):
        cases = self.root / "cases.json"
        cases.write_text(json.dumps(RULES), encoding="utf-8")
        command = [sys.executable, "-m", "orchestration", "--root", str(self.root),
                   "run", "--cases", str(cases)]
        live = subprocess.run(command+["--mode", "live"], cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(live.returncode, 2)
        self.assertIn("--allow-paid", live.stderr)
        self.assertFalse((self.root/".dream-loop").exists())
        mock = subprocess.run(command, cwd=ROOT, capture_output=True, text=True, check=True)
        self.assertEqual(json.loads(mock.stdout)["status"], "staged")

    def test_budget_is_persistent_and_serialized(self):
        other = State(self.root / "state.db")
        self.addCleanup(other.db.close)
        ticket = self.state.reserve("a", "openai", "2099-01-01", 100, 100, 150)
        with self.assertRaisesRegex(Blocked, "Run budget"):
            other.reserve("a", "claude", "2099-01-01", 1, 100, 150)
        with self.assertRaisesRegex(Blocked, "daily"):
            other.reserve("b", "claude", "2099-01-01", 51, 100, 150)
        self.state.settle(ticket, 50, 1, 2)
        self.assertIsInstance(other.reserve("b", "claude", "2099-01-01", 100, 100, 150), int)

    def test_budget_validation(self):
        for val in ("NaN", "inf", "0", "-1", "1e-10", True):
            with self.assertRaises(Blocked):
                usd(val)

    @staticmethod
    def config():
        entry = {"model": "sample-pinned", "context_limit": 4096,
                 "max_output_tokens": 128, "input_usd_per_million_upper": "2",
                 "output_usd_per_million_upper": "10"}
        return check_config(json.dumps({"openai": entry, "claude": entry}))

    @patch.dict(os.environ, {"OPENAI_API_KEY": "fake-o", "ANTHROPIC_API_KEY": "fake-c"})
    def test_provider_wire_format_with_fake_transport(self):
        sent = []

        def fake(url, headers, body):
            sent.append((url, headers, body))
            if url.endswith("/responses"):
                return {"status": "completed", "usage": {"input_tokens": 19, "output_tokens": 3},
                        "output": [{"type": "message", "role": "assistant", "content":
                                    [{"type": "output_text", "text": '{"ok":true}'}]}]}
            return {"stop_reason": "end_turn", "usage": {"input_tokens": 19, "cache_read_input_tokens": 4,
                    "output_tokens": 3}, "content": [{"type": "text", "text": '{"ok":true}'}]}

        p = Paid(self.state, "wire", self.config(), 50000, 50000, True, sender=fake)
        self.assertEqual(p.call("openai", {"role": "reviewer"}), {"ok": True})
        self.assertEqual(p.call("claude", {"role": "writer"}), {"ok": True})
        self.assertEqual(sent[0][0], "https://api.openai.com/v1/responses")
        self.assertEqual(sent[1][0], "https://api.anthropic.com/v1/messages")
        self.assertEqual(sent[0][2]["tools"], [])
        self.assertIs(sent[0][2]["store"], False)
        self.assertNotIn("tools", sent[1][2])
        self.assertNotIn("fake-", json.dumps(list(self.state.events("wire"))))
        self.assertEqual([x["data"]["micro_usd"] for x in self.state.events("wire") if x["kind"] == "usage"], [68, 76])

    @patch.dict(os.environ, {"OPENAI_API_KEY": "fake-o", "ANTHROPIC_API_KEY": "fake-c"})
    def test_timeout_keeps_reservation_and_never_retries(self):
        calls = []

        def timeout(*args):
            calls.append(args)
            raise Blocked("Uncertain response")

        with self.assertRaisesRegex(Blocked, "explicit"):
            Paid(self.state, "budget", self.config(), 9500, 9500, False, sender=timeout)
        agent = Paid(self.state, "budget", self.config(), 9500, 9500, True, sender=timeout)
        with self.assertRaisesRegex(Blocked, "Uncertain"):
            agent.call("openai", {})
        with self.assertRaisesRegex(Blocked, "budget"):
            agent.call("claude", {})
        self.assertEqual(len(calls), 1)

    def test_truncated_and_broken_usage(self):
        answer = {"status": "incomplete", "usage": {"input_tokens": 4, "output_tokens": 10}, "output": []}
        self.assertFalse(decode("openai", answer)[3])
        answer["usage"]["input_tokens"] = True
        with self.assertRaises(Blocked):
            decode("openai", answer)


if __name__ == "__main__":
    unittest.main()

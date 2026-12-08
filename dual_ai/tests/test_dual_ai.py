from contextlib import redirect_stderr
from decimal import Decimal
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from dual_ai.__main__ import demo, main
from dual_ai.providers import Provider, StopRun
from dual_ai.runner import Loop, Memory, structured
from dual_ai.workspace import DockerChecks, apply_patch, check_config, git, png


class LoopTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)

    def test_demo_roles_fail_then_pass_and_persist(self):
        with patch("dual_ai.providers.post", side_effect=AssertionError("network not allowed")):
            result = demo(self.root / "state")
        self.assertEqual((result["status"], result["calls"], result["charged_usd"]), ("accepted", 4, "0"))
        events = [json.loads(e) for e in Path(result["event_log"]).read_text().splitlines()]
        self.assertEqual([(e["builder"], e["reviewer"]) for e in events if e["event"] == "roles"],
                         [("openai", "anthropic"), ("anthropic", "openai")])
        self.assertEqual([e["exit"] for e in events if e["event"] == "check"], [1, 0])
        self.assertTrue(Path(result["patch"]).is_file())
        fresh = Memory(self.root / "state" / "memory.sqlite3")
        self.assertEqual(len(fresh.context()["passed_runs"]), 1)
        self.assertEqual(fresh.context()["active_skills"], [])
        fresh.promote(result["skill_candidate"])
        self.assertEqual(len(Memory(fresh.path).context()["active_skills"]), 1)
        with self.assertRaises(StopRun):
            fresh.promote(result["skill_candidate"])

    def test_no_paid_permission_precedes_config_and_docker(self):
        stderr = io.StringIO()
        with redirect_stderr(stderr), patch("dual_ai.__main__.Provider") as provider:
            exit_code = main(["run", "--config", "nonexistent.json", "--task", "test", "--budget-usd", "1"])
        self.assertEqual(exit_code, 2)
        self.assertIn("--allow-paid", stderr.getvalue())
        provider.assert_not_called()

    def test_budget_blocks_before_call(self):
        class Fake:
            def estimate(self, *_):
                return Decimal("1.01")
            def call(self, *_):
                raise AssertionError("budget must block")
        loop = Loop(self.root, {"openai": Fake()}, None, Decimal("1"), 4)
        with self.assertRaisesRegex(StopRun, "Limit"):
            loop.model("openai", 1, "builder", {}, [])
        self.assertEqual(loop.calls, 0)

    def test_uncertain_call_keeps_reservation(self):
        class Fake:
            def estimate(self, *_):
                return Decimal("0.3")
            def call(self, *_):
                raise TimeoutError
        loop = Loop(self.root, {"openai": Fake()}, None, Decimal("1"), 4)
        with self.assertRaisesRegex(StopRun, "TimeoutError"):
            loop.model("openai", 1, "builder", {}, [])
        self.assertEqual((loop.charged, loop.calls), (Decimal("0.3"), 1))

    def test_reported_budget_overrun(self):
        class Fake:
            def estimate(self, *_):
                return Decimal("0.3")
            def call(self, *_):
                return "{}", Decimal("1.1"), True
        loop = Loop(self.root, {"openai": Fake()}, None, Decimal("1"), 4)
        with self.assertRaisesRegex(StopRun, "Keine weiteren Aufrufe"):
            loop.model("openai", 1, "builder", {}, [])
        self.assertEqual(loop.charged, Decimal("1.1"))

    def test_review_approval_cannot_override_failed_tests(self):
        from dual_ai.__main__ import DemoProvider
        def approve_original(self, prompt, images):
            if prompt.startswith("Act as builder"):
                prompt = prompt.split('"previous"')[0] + '"previous": {}'
                return original(self, prompt, images)
            return '{"verdict":"approve","tip_approved":true,"feedback":"ok"}', Decimal(0), True
        original = DemoProvider.call
        with patch.object(DemoProvider, "call", approve_original):
            result = demo(self.root / "state")
        self.assertEqual(result["status"], "stopped")
        self.assertIsNone(result["patch"])
        self.assertEqual(Memory(self.root / "state" / "memory.sqlite3").list_tips(), [])

    def test_protected_patch(self):
        f = self.root / "SKILL.md"
        f.write_text("before\n")
        git(self.root, "init", "--quiet", "--template=")
        git(self.root, "add", ".")
        git(self.root, "-c", "user.name=Test", "-c", "user.email=test@example.com", "commit", "-qm", "base")
        patch_text = ("diff --git a/SKILL.md b/SKILL.md\n--- a/SKILL.md\n+++ b/SKILL.md\n"
                      "@@ -1 +1 @@\n-before\n+after\n")
        with self.assertRaisesRegex(StopRun, "Geschützter"):
            apply_patch(self.root, patch_text, ["SKILL.md"])

    def test_invalid_visual_output_cannot_be_read(self):
        img = self.root / "current.png"
        img.write_bytes(b"not an image")
        with self.assertRaisesRegex(StopRun, "Keine PNG"):
            png(img)

    def test_examples_are_valid_workspace_configuration(self):
        fixture = Path(__file__).resolve().parents[1] / "config.example.json"
        check_config(json.loads(fixture.read_text()))

    def test_review_requires_exact_verdict_and_boolean(self):
        with self.assertRaises(StopRun):
            structured('{"verdict":"approved","feedback":"ok","tip_approved":1}', review=True)

    def test_container_run_uses_pinned_image_without_network(self):
        from subprocess import CompletedProcess
        ident = "sha256:" + "a" * 64
        check = {"id": "test", "image": "example:1", "argv": ["fake-test", "--arg"]}
        with patch("dual_ai.workspace.shutil.which", return_value="/usr/bin/docker"), patch(
            "dual_ai.workspace.subprocess.run", side_effect=[
                CompletedProcess([], 0, stdout=ident + "\n"), CompletedProcess([], 0), CompletedProcess([], 0)
            ]
        ) as process:
            runner = DockerChecks([check])
            code, _ = runner(check, self.root, self.root / "output")
        self.assertEqual(code, 0)
        command = process.call_args_list[1].args[0]
        self.assertIn("--network=none", command)
        self.assertIn("--pull=never", command)
        self.assertIn(f"type=bind,src={self.root},dst=/project,readonly", command)
        self.assertEqual(command[-3:], ["fake-test", ident, "--arg"])


class ProviderTests(unittest.TestCase):
    def test_api_adapters_use_no_tools_and_meter_usage(self):
        config = {"model": "fake-model", "input_usd_per_million": "2",
                  "output_usd_per_million": "4", "max_output_tokens": 64}
        for name, response in [
            ("openai", {"status": "completed", "output": [
                {"type": "message", "content": [{"type": "output_text", "text": "{}"}]}],
                "usage": {"input_tokens": 12, "output_tokens": 9}}),
            ("anthropic", {"stop_reason": "end_turn", "content": [{"type": "text", "text": "{}"}],
                           "usage": {"input_tokens": 12, "output_tokens": 9}}),
        ]:
            with self.subTest(name=name), patch.dict("os.environ", {"OPENAI_API_KEY": "fake",
                                                                     "ANTHROPIC_API_KEY": "fake"}), patch(
                "dual_ai.providers.post", return_value=response
            ) as transport:
                provider = Provider(name, config, True)
                text, charged, complete = provider.call("test", [("target", b"test-image")])
                self.assertEqual((text, charged, complete), ("{}", Decimal("0.00006"), True))
                payload = transport.call_args.args[2]
                self.assertNotIn("tools", payload)
                self.assertEqual(len((payload.get("messages") or payload["input"])[0]["content"]), 2)

    def test_claude_cli_rejects_visual_mode_preflight(self):
        with self.assertRaisesRegex(StopRun, "PNG"):
            Provider("anthropic", {"mode": "cli", "reserve_usd_per_call": 1}, True)


if __name__ == "__main__":
    unittest.main()

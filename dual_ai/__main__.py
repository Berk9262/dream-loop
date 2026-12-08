"""Python entry point. No provider is contacted without an explicit live opt-in."""
import argparse
from decimal import Decimal
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

from .providers import Provider, StopRun, money
from .runner import Loop, Memory
from .workspace import DockerChecks, check_config, git, png

DEMO_TASK = "Make the greet function return Hello, <name>! without changing tests."
DEMO_CFG = {"allowed_paths": ["greet.py"], "context_paths": ["greet.py", "test_greet.py"],
            "checks": [{"id": "unit", "image": "unused", "argv": ["python3", "-m", "unittest"]}]}


class DemoProvider:
    def estimate(self, prompt, images):
        return Decimal(0)

    def call(self, prompt, images):
        if prompt.startswith("Act as builder"):
            second = '"previous": {}' not in prompt
            new = 'return f"Hello, {name}!"' if second else 'return "Hello!"'
            answer = {"patch": "diff --git a/greet.py b/greet.py\n--- a/greet.py\n+++ b/greet.py\n"
                      "@@ -1,2 +1,2 @@\n def greet(name):\n-    return name\n+    " + new + "\n",
                      "summary": "Include the name in the greeting.",
                      "tip": {"text": "Test greetings with more than one distinct name.",
                              "check_id": "unit"}}
        else:
            passed = '"exit": 0' in prompt
            answer = {"verdict": "approve" if passed else "changes", "tip_approved": passed,
                      "feedback": "Two names checked." if passed else "Include the actual name."}
        return json.dumps(answer), Decimal(0), True


def demo(state):
    with tempfile.TemporaryDirectory(prefix="dream-loop-demo-") as tmp:
        repo = Path(tmp)
        (repo / "greet.py").write_text("def greet(name):\n    return name\n")
        (repo / "test_greet.py").write_text(
            'import unittest\nfrom greet import greet\n\nclass TestGreeting(unittest.TestCase):\n'
            '    def test_names(self):\n        for name in ("Glutzahn", "Zunderling"):\n'
            '            self.assertEqual(greet(name), f"Hello, {name}!")\n')
        git(repo, "init", "--quiet", "--template=")
        git(repo, "add", ".")
        git(repo, "-c", "user.name=Dream Loop", "-c", "user.email=local@dream-loop.invalid",
            "commit", "-qm", "Demo")
        def check(_check, source, _output):
            result = subprocess.run([sys.executable, "-B", "-m", "unittest", "-q"],
                                    cwd=source, capture_output=True, text=True, timeout=15)
            return result.returncode, result.stdout + result.stderr
        loop = Loop(state, {"openai": DemoProvider(), "anthropic": DemoProvider()},
                    check, Decimal(0), 4)
        return loop.run(repo, DEMO_CFG, DEMO_TASK, 2, "openai", None)


def parser():
    top = argparse.ArgumentParser(description="Dream Loop Dual AI")
    top.add_argument("--state-dir", type=Path, help="Override the local Dream Loop state directory.")
    sub = top.add_subparsers(dest="action", required=True)
    sub.add_parser("demo", help="Run the zero-network two-round example.")
    run = sub.add_parser("run", help="Run both configured live providers.")
    run.add_argument("--repo", type=Path, default=Path("."))
    run.add_argument("--config", type=Path, required=True)
    run.add_argument("--task", required=True)
    run.add_argument("--allow-paid", action="store_true")
    run.add_argument("--budget-usd", required=True)
    run.add_argument("--rounds", type=int, default=2, choices=range(2, 7))
    run.add_argument("--max-calls", type=int, default=4, choices=range(4, 13))
    run.add_argument("--start", default="openai", choices=("openai", "anthropic"))
    tips = sub.add_parser("skills", help="List or activate verified skill suggestions.")
    tips.add_argument("--demo", action="store_true")
    tips.add_argument("--approve", metavar="TIP_ID")
    return top


def main(argv=None):
    args = parser().parse_args(argv)
    try:
        os.umask(0o077)
        if args.action == "run":
            if not args.allow_paid:
                raise StopRun("Kein Live-Aufruf ohne ausdrückliches --allow-paid.")
            budget = money(args.budget_usd)
            if args.max_calls < 2 * args.rounds:
                raise StopRun("--max-calls muss mindestens doppelt so groß wie --rounds sein.")
            if not 1 <= len(args.task.strip()) <= 8000:
                raise StopRun("Aufgabe muss zwischen 1 und 8000 Zeichen lang sein.")
            root = Path(git(args.repo.resolve(), "rev-parse", "--show-toplevel").stdout.decode().strip())
        else:
            root = Path.cwd()
        suffix = "dual-ai-demo" if args.action == "demo" or getattr(args, "demo", False) else "dual-ai"
        state = (args.state_dir or root / ".dream-loop" / suffix).resolve()
        if args.action == "demo":
            result = demo(state)
        elif args.action == "skills":
            state.mkdir(parents=True, exist_ok=True, mode=0o700)
            memory = Memory(state / "memory.sqlite3")
            if args.approve:
                memory.promote(args.approve)
            print(json.dumps(memory.list_tips(), indent=2, ensure_ascii=False))
            return 0
        else:
            cfg = json.loads(args.config.read_text())
            check_config(cfg)
            visual = cfg.get("visual")
            image = png(Path(visual["target_png"]).resolve()) if visual else None
            checks = DockerChecks(cfg["checks"])
            providers = {name: Provider(name, cfg["providers"][name], bool(visual))
                         for name in ("openai", "anthropic")}
            result = Loop(state, providers, checks, budget, args.max_calls).run(
                root, cfg, args.task, args.rounds, args.start, image)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0 if result["status"] == "accepted" else 1
    except (StopRun, OSError, ValueError, TypeError, KeyError, AttributeError,
            subprocess.SubprocessError) as error:
        print(f"Dream Loop: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())

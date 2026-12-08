"""python -m orchestration --help"""
import argparse
from pathlib import Path
import sqlite3
import sys

from .checks import Blocked, dumps, must, read, rubric, TARGETS
from .loop import apply, build_loop, DemoAgent, show
from .providers import Paid, check_config, estimate, micros, usd, PROVIDERS
from .state import State


def state_for(root):
    path = root / ".dream-loop"
    must(not path.is_symlink() and not path.is_junction(), "Unsafe .dream-loop directory")
    path.mkdir(mode=0o700, exist_ok=True)
    return State(path / "orchestrator.sqlite3")


def main(argv=None):
    cli = argparse.ArgumentParser(description="Review and stage Dream Loop Markdown changes")
    cli.add_argument("--root", type=Path, default=Path.cwd())
    sub = cli.add_subparsers(dest="cmd", required=True)
    run = sub.add_parser("run")
    run.add_argument("--mode", choices=("mock", "live"), default="mock")
    run.add_argument("--target", choices=sorted(TARGETS), default="SKILL.md")
    run.add_argument("--rounds", default=2, type=int, choices=range(1, 5))
    run.add_argument("--start", default="openai", choices=PROVIDERS)
    run.add_argument("--task", default="Add a reproducible evidence checkpoint")
    run.add_argument("--cases", required=True, type=Path)
    run.add_argument("--config", type=Path)
    run.add_argument("--allow-paid", action="store_true")
    run.add_argument("--run-budget-usd")
    run.add_argument("--daily-budget-usd")
    quote = sub.add_parser("quote", help="Compute offline reservation ceilings from model/rate config")
    quote.add_argument("--config", type=Path, required=True)
    quote.add_argument("--rounds", default=2, type=int, choices=range(1, 5))
    sub.add_parser("diff").add_argument("run")
    sub.add_parser("events").add_argument("run", nargs="?")
    memory = sub.add_parser("memory")
    memory.add_argument("--target", choices=sorted(TARGETS), default="SKILL.md")
    promote = sub.add_parser("apply")
    promote.add_argument("run")
    promote.add_argument("--confirm-sha256", required=True)
    args = cli.parse_args(argv)
    state = None
    try:
        if args.cmd == "quote":
            cfg = check_config(read(args.config, 8192))
            totals = {p: estimate(c, c["context_limit"], c["max_output_tokens"]) for p, c in cfg.items()}
            print(dumps({"per_call_micro_usd": totals,
                "all_calls_reserved_upper_micro_usd": sum(totals.values()) * args.rounds,
                "max_calls": 2 * args.rounds}))
            return 0
        root = args.root.resolve(strict=True)
        must((root/"SKILL.md").is_file(), "Choose the Dream Loop repository root")
        if args.cmd == "run":
            must(args.mode != "live" or (args.allow_paid and args.config and
                args.run_budget_usd and args.daily_budget_usd),
                "Live requires --allow-paid, --config, --run-budget-usd and --daily-budget-usd")
            if args.mode == "live":
                cfg = check_config(read(args.config, 8192))
                run_cap, day_cap = micros(usd(args.run_budget_usd)), micros(usd(args.daily_budget_usd))
                must(run_cap <= day_cap, "Run budget cannot exceed the daily budget")

                def factory(id_):
                    return Paid(state, id_, cfg, run_cap, day_cap, args.allow_paid)
            else:
                factory = lambda _: DemoAgent()
            must(0 < len(args.task.strip()) <= 1000, "Task must be 1–1000 characters")
            cases = rubric(read(args.cases, 16000))
            state = state_for(root)
            run_id, status = build_loop(state, factory, args.mode, root, args.target, args.task,
                                        cases, args.rounds, args.start)
            print(dumps({"run": run_id, "status": status, "mode": args.mode}))
            return 0 if status == "staged" else 3
        state = state_for(root)
        if args.cmd == "diff":
            # JSON escaped line content is not needed for this user-requested raw diff.
            diff = show(state, args.run)
            print("".join(c if c in "\n\t" or ord(c) >= 32 and ord(c) != 127 else f"\\x{ord(c):02x}" for c in diff), end="")
        elif args.cmd == "events":
            for event in state.events(args.run):
                print(dumps(event))
        elif args.cmd == "memory":
            print(dumps(state.lessons("live", args.target)))
        elif args.cmd == "apply":
            apply(state, root, args.run, args.confirm_sha256)
            print(dumps({"run": args.run, "status": "applied_locally"}))
        return 0
    except Blocked as error:
        print(f"Stopped: {error}", file=sys.stderr)
        return 2
    except (OSError, sqlite3.Error, UnicodeError) as error:
        print(f"Stopped: {type(error).__name__}; check file access/encoding and local database", file=sys.stderr)
        return 2
    finally:
        if state is not None:
            state.db.close()


if __name__ == "__main__":
    raise SystemExit(main())

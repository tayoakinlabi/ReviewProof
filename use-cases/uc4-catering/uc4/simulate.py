"""Two simulated weeks. Each step of the story runs as a separate program.

    python -m uc4.simulate runs/NAME [--seed N]

**The reviewers behave as programmed, so no figure here is a result about people.**
"""

import argparse
import subprocess
import sys
from pathlib import Path

from uc4 import app, checks, stages, story


def run_step(label: str, run: app.Run, seed: int) -> None:
    command = [sys.executable, "-m", "uc4.stages", label, str(run.folder), "--seed", str(seed)]
    done = subprocess.run(
        command, cwd=app.PROJECT, capture_output=True, text=True, encoding="utf-8"
    )
    if done.returncode != 0:
        raise RuntimeError(f"step {label} failed:\n{done.stdout}{done.stderr[-3000:]}")


def report(run: app.Run) -> None:
    settings = ["--config", run.settings, *run.databases, "--expect-head", run.head]
    for kind in ("html", "csv"):
        app.rp(
            "report",
            *settings,
            "--individuals",
            "--format",
            kind,
            "--out",
            run.folder / f"report.{kind}",
        )


def simulate(folder: Path, seed: int = stages.SEED) -> app.Run:
    run = app.Run(Path(folder).resolve())
    run.set_up()
    for step in story.STORY:
        run_step(step.label, run, seed)
        if step.label == story.HEAD_AFTER:
            app.rp("verify", *run.databases, "--export-head", run.head)
    report(run)
    return run


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Run UC4's two simulated weeks (made-up data).")
    parser.add_argument("folder", help="a new folder for this run, such as runs/weeks-1")
    parser.add_argument("--seed", type=int, default=stages.SEED)
    args = parser.parse_args(argv)
    run = simulate(Path(args.folder), args.seed)
    print(f"Two simulated weeks finished in {run.folder}. Reviewers behave as programmed.\n")
    passed = checks.show(checks.check(run.folder, args.seed))
    print(f"\nReport: {run.folder / 'report.html'}")
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())

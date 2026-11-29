"""A simulated week. Each day's intake, review and resume run as separate programs.

    python -m uc2.simulate runs/NAME [--seed N]

**The reviewers behave as programmed, so no figure here is a result about people.**
"""

import argparse
import subprocess
import sys
from pathlib import Path

from uc2 import app, checks, stages

#: The head is exported after this many days, and checked again at the end.
HEAD_AFTER_DAY = 3


def stage(name: str, run: app.Run, day: int, seed: int, per_day: list[int]) -> None:
    command = [
        sys.executable,
        "-m",
        "uc2.stages",
        name,
        str(run.folder),
        "--day",
        str(day),
        "--seed",
        str(seed),
        "--per-day",
        ",".join(map(str, per_day)),
    ]
    done = subprocess.run(
        command, cwd=app.PROJECT, capture_output=True, text=True, encoding="utf-8"
    )
    if done.returncode != 0:
        raise RuntimeError(f"{name} for day {day} failed:\n{done.stdout}{done.stderr[-3000:]}")


def simulate(folder: Path, seed: int = 1, per_day=stages.PER_DAY) -> app.Run:
    app.refuse_tracing()
    run = app.Run(Path(folder).resolve())
    run.set_up()
    for day in range(len(per_day)):
        for name in ("intake", "review", "resume"):
            stage(name, run, day, seed, list(per_day))
        if day + 1 == min(HEAD_AFTER_DAY, len(per_day)):
            app.rp("verify", *run.databases, "--export-head", run.head)
    settings = ["--config", app.SETTINGS, *run.databases, "--expect-head", run.head]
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
    return run


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Run UC2's simulated week (made-up data).")
    parser.add_argument("folder", help="a new folder for this run, such as runs/week-1")
    parser.add_argument("--seed", type=int, default=1)
    args = parser.parse_args(argv)
    run = simulate(Path(args.folder), args.seed)
    print(f"Simulated week finished in {run.folder}. Reviewers behave as programmed.\n")
    passed = checks.show(checks.check(run.folder, args.seed))
    print(f"\nReport: {run.folder / 'report.html'}")
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())

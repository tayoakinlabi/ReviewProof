"""A simulated week: two simulated reviewers check made-up work orders.

    python -m uc1.simulate runs/NAME [--seed N]

**The reviewers behave as programmed, so no figure here is a result about people.**
"""

import argparse
import random
from datetime import datetime, timedelta, timezone
from pathlib import Path

from reviewproof import Item, Oversight
from reviewproof.simulator import CAREFUL, RUBBER_STAMP, SimulatedClock, run_session

from uc1 import app, checks, proposals
from uc1.reviewers import MaintenanceReviewer

#: Real requests each reviewer handles on each of the five days: 72 in the week. At a 20%
#: planted share that brings about 18 planted items, by chance more or fewer.
PER_DAY = [15, 15, 14, 14, 14]
REVIEWERS = {"r-201": (CAREFUL, 9), "r-202": (RUBBER_STAMP, 13)}  # ID: profile, start hour
#: The head is exported after this many days, and checked again at the end.
HEAD_AFTER_DAY = 3


def simulate(folder: Path, seed: int = 1, per_day=PER_DAY) -> app.Run:
    run = app.Run(folder)
    run.set_up()
    rng = random.Random(seed)
    monday = datetime.fromisoformat(proposals.WEEK[0]).replace(tzinfo=timezone.utc)
    clock = SimulatedClock(monday.replace(hour=7))
    system = run.system()
    requests = proposals.Requests(app.planted_numbers(), seed)
    number = 0

    with Oversight(
        app.config(),
        app.QUEUE,
        run.db,
        run.planted_db,
        rng=random.Random(rng.random()),
        clock=clock,
    ) as oversight:
        reviewers = {
            reviewer_id: MaintenanceReviewer(
                reviewer_id,
                profile,
                oversight.planted.all(),
                random.Random(rng.random()),
                notes=run.decisions,
            )
            for reviewer_id, (profile, _) in REVIEWERS.items()
        }
        pauses = random.Random(rng.random())
        for day, count in enumerate(per_day):
            for reviewer_id, (_, hour) in REVIEWERS.items():
                clock.move_to(monday + timedelta(days=day, hours=hour))
                items = []
                for _ in range(count):
                    number += 1
                    items.append(
                        Item(requests.next(proposals.WEEK[day]), target_id=f"WO-{number:05d}")
                    )
                run_session(
                    oversight, reviewers[reviewer_id], items, clock, system.save, rng=pauses
                )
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
    parser = argparse.ArgumentParser(description="Run UC1's simulated week (made-up data).")
    parser.add_argument("folder", help="a new folder for this run, such as runs/week-1")
    parser.add_argument("--seed", type=int, default=1)
    args = parser.parse_args(argv)
    run = simulate(Path(args.folder), args.seed)
    print(f"Simulated week finished in {run.folder}. Reviewers behave as programmed.\n")
    passed = checks.show(checks.check(run.folder))
    print(f"\nReport: {run.folder / 'report.html'}")
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())

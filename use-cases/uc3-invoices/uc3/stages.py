"""The three stages of a day, each run as its own program:

    python -m uc3.stages intake RUN-FOLDER --day N [--seed S]
    python -m uc3.stages review RUN-FOLDER --day N [--seed S]
    python -m uc3.stages resume RUN-FOLDER --day N [--seed S]

**Intake** starts one agent run for each invoice, which pauses at the payment. **Review** lets
each simulated reviewer decide the tickets waiting for them. **Resume** continues the paused
runs whose real payment has been decided. It runs after all of a day's reviews, never straight
after a decision, because a resumed agent could show which item was real.

Only what is on disk passes between them.
"""

import argparse
import asyncio
import os
import random
import sys
from pathlib import Path

from reviewproof import Oversight
from reviewproof.simulator import CAREFUL, RUBBER_STAMP, SimulatedClock

from uc3 import app, cases
from uc3.agent import InvoiceAgent
from uc3.desk import REVIEWERS, Desk
from uc3.reviewers import InvoiceReviewer

#: Invoices on each of the five days: 144 in the week, 72 for each reviewer. At a 20% planted
#: share that brings about 18 planted items to each, by chance more or fewer.
PER_DAY = [29, 29, 29, 29, 28]
#: The simulated week used by default. Seed 1 gives a week in which the careful reviewer rejects
#: no real payment, so it cannot show what happens after one; seed 2 has rejections and edits.
SEED = 2
PROFILES = {REVIEWERS[0]: (CAREFUL, 9), REVIEWERS[1]: (RUBBER_STAMP, 13)}  # profile, hour


def week_cases(seed: int, per_day: list[int]) -> list[list[dict]]:
    return cases.week(app.taken_numbers(), seed, per_day)


def intake(run: app.Run, day: int, seed: int, per_day: list[int]) -> None:
    desk = Desk(run.desk)
    clock = SimulatedClock(app.at(cases.WEEK[day], 7))
    agent = InvoiceAgent(run, desk, clock, random.Random(f"{seed}-intake-{day}"))
    first = sum(per_day[:day])
    for position, proposal in enumerate(week_cases(seed, per_day)[day]):
        clock.advance(20)
        run_id = proposal["invoice_ref"]
        desk.add_run(run_id)
        asyncio.run(agent.start(run_id, f"PAY-{first + position + 1:06d}", proposal))


def review(run: app.Run, day: int, seed: int) -> None:
    desk = Desk(run.desk)
    clock = SimulatedClock(app.at(cases.WEEK[day], 8))
    with Oversight(app.config(), app.QUEUE, run.db, run.planted_db, clock=clock) as oversight:
        library = oversight.planted.all()
        for reviewer_id, (profile, hour) in PROFILES.items():
            clock.move_to(app.at(cases.WEEK[day], hour))
            rng = random.Random(f"{seed}-review-{day}-{reviewer_id}")
            person = InvoiceReviewer(reviewer_id, profile, library, rng, notes=run.decisions)
            waiting = desk.waiting_tickets(reviewer_id)
            rng.shuffle(waiting)  # never in the order things arrived
            for position, (token, payload) in enumerate(waiting):
                clock.advance(rng.uniform(2, 10))
                oversight.shown(token, reviewer_id)
                clock.advance(person.seconds())
                decision, final = person.judge(payload, position)
                oversight.decided(token, reviewer_id, decision, final_payload=final)
                # The same for every ticket, real or planted.
                if decision.value == "reject":
                    status = oversight.settle(token)
                else:
                    status = oversight.settle(token, final or payload)
                if final is not None:
                    desk.keep_edit(status.key, payload, final)
                desk.mark_decided(token)


def resume(run: app.Run, day: int, seed: int, write=None) -> list[str]:
    """Continue every paused run whose real payment has been decided. Returns the runs that
    failed. **A failed run is never run again here:** a person must check what happened.
    """
    desk = Desk(run.desk)
    clock = SimulatedClock(app.at(cases.WEEK[day], 18))
    agent = InvoiceAgent(run, desk, clock, random.Random(f"{seed}-resume-{day}"), write)
    failed = []
    for run_id in desk.paused_runs():
        clock.advance(5)
        try:
            outcome = asyncio.run(agent.resume(run_id))
        except Exception as error:
            cause = error.__cause__ or error  # the SDK wraps a tool's error
            desk.end_run(run_id, "failed", type(cause).__name__)
            failed.append(run_id)
            continue
        if outcome == "finished":
            desk.end_run(run_id, "done")
    return failed


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Run one stage of one day (made-up data).")
    parser.add_argument("stage", choices=["intake", "review", "resume"])
    parser.add_argument("folder")
    parser.add_argument("--day", type=int, required=True, help="from 0")
    parser.add_argument("--seed", type=int, default=SEED)
    parser.add_argument("--per-day", default=",".join(map(str, PER_DAY)))
    args = parser.parse_args(argv)
    run = app.Run(Path(args.folder))
    # Before any agent is built or run.
    app.turn_tracing_off()
    app.refuse_other_computers(run.connections)
    Desk(run.desk).record_stage(args.stage, args.day, os.getpid())
    if args.stage == "intake":
        intake(run, args.day, args.seed, [int(n) for n in args.per_day.split(",")])
    elif args.stage == "review":
        review(run, args.day, args.seed)
    else:
        failed = resume(run, args.day, args.seed)
        if failed:
            print(f"These runs failed and need a person: {', '.join(failed)}", file=sys.stderr)
            return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

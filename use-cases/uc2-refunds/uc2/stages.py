"""The three stages of a day, each run as its own program:

    python -m uc2.stages intake RUN-FOLDER --day N [--seed S]
    python -m uc2.stages review RUN-FOLDER --day N [--seed S]
    python -m uc2.stages resume RUN-FOLDER --day N [--seed S]

**Intake** starts one agent run for each case, which pauses at the refund. **Review** lets each
simulated reviewer decide the tickets waiting for them. **Resume** continues the paused runs
whose real refund has been decided. It runs after all of a day's reviews, never straight after
a decision, because a resumed agent could show which item was real.

Only what is on disk passes between them.
"""

import argparse
import os
import random
import sys
from datetime import timedelta
from pathlib import Path

from langgraph.checkpoint.sqlite import SqliteSaver
from reviewproof import Oversight
from reviewproof.simulator import CAREFUL, RUBBER_STAMP, SimulatedClock

from uc2 import agent, app, cases
from uc2.desk import REVIEWERS, Desk
from uc2.reviewers import RefundReviewer

#: Cases on each of the five days: 144 in the week, 72 for each reviewer. At a 20% planted
#: share that brings about 18 planted items to each, by chance more or fewer.
PER_DAY = [29, 29, 29, 29, 28]
PROFILES = {REVIEWERS[0]: (CAREFUL, 9), REVIEWERS[1]: (RUBBER_STAMP, 13)}  # profile, hour


def week_cases(seed: int, per_day: list[int]) -> list[list[dict]]:
    """The week's proposals, day by day. The same in every program that asks."""
    dates = [cases.WEEK[day] for day, count in enumerate(per_day) for _ in range(count)]
    stream = cases.Cases(*app.taken_numbers(), seed=seed)
    everything = stream.take(len(dates), dates)
    days, start = [], 0
    for count in per_day:
        days.append(everything[start : start + count])
        start += count
    return days


def intake(run: app.Run, day: int, seed: int, per_day: list[int]) -> None:
    desk = Desk(run.desk)
    clock = SimulatedClock(app.at(cases.WEEK[day], 7))
    step = agent.make_step(run, desk, clock, random.Random(f"{seed}-intake-{day}"))
    first = sum(per_day[:day])
    with SqliteSaver.from_conn_string(str(run.agent_state)) as saver:
        graph = agent.build(saver, step)
        for position, proposal in enumerate(week_cases(seed, per_day)[day]):
            clock.advance(20)
            thread = proposal["case_id"]
            config = agent.thread_config(thread)
            desk.add_run(thread)
            graph.invoke(agent.start_message(f"RF-{first + position + 1:06d}", proposal), config)
            if not graph.get_state(config).interrupts:
                raise RuntimeError(f"the run for {thread} did not pause for review")


def review(run: app.Run, day: int, seed: int) -> None:
    desk = Desk(run.desk)
    clock = SimulatedClock(app.at(cases.WEEK[day], 8))
    with Oversight(app.config(), app.QUEUE, run.db, run.planted_db, clock=clock) as oversight:
        library = oversight.planted.all()
        for reviewer_id, (profile, hour) in PROFILES.items():
            clock.move_to(app.at(cases.WEEK[day], hour))
            rng = random.Random(f"{seed}-review-{day}-{reviewer_id}")
            person = RefundReviewer(reviewer_id, profile, library, rng, notes=run.decisions)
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
    """Continue every paused run whose real refund has been decided. Returns the runs that
    failed. **A failed run is never run again here:** a person must check what happened.
    """
    desk = Desk(run.desk)
    clock = SimulatedClock(app.at(cases.WEEK[day], 18))
    step = agent.make_step(run, desk, clock, random.Random(f"{seed}-resume-{day}"), write)
    failed = []
    with SqliteSaver.from_conn_string(str(run.agent_state)) as saver:
        graph = agent.build(saver, step)
        for thread in desk.paused_runs():
            config = agent.thread_config(thread)
            command = step.resume_command(graph, config)
            if command is None:
                continue  # not decided yet
            clock.advance(timedelta(seconds=5).total_seconds())
            try:
                graph.invoke(command, config)
            except Exception as error:
                desk.end_run(thread, "failed", type(error).__name__)
                failed.append(thread)
                continue
            if graph.get_state(config).next:
                raise RuntimeError(f"the run for {thread} did not finish")
            desk.end_run(thread, "done")
    return failed


def main(argv=None) -> int:
    app.refuse_tracing()
    parser = argparse.ArgumentParser(description="Run one stage of one day (made-up data).")
    parser.add_argument("stage", choices=["intake", "review", "resume"])
    parser.add_argument("folder")
    parser.add_argument("--day", type=int, required=True, help="from 0")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--per-day", default=",".join(map(str, PER_DAY)))
    args = parser.parse_args(argv)
    run = app.Run(Path(args.folder))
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

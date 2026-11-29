"""One step of the story, run as its own program:

    python -m uc4.stages STEP-LABEL RUN-FOLDER [--seed S]

**Intake** starts one agent run for each order, which pauses at the kitchen order. **Review**
first moves waiting tickets away from anyone no longer qualified, then lets each qualified
simulated reviewer decide theirs. **Resume** continues the paused runs whose real order has
been decided. It runs after all of a day's reviews, never straight after a decision, because a
resumed agent could show which item was real. The other steps are qualification sessions and
QA administration.

Only what is on disk passes between them.
"""

import argparse
import asyncio
import json
import os
import random
import sqlite3
import sys
from contextlib import closing
from pathlib import Path

from reviewproof.adapters.pydantic_ai import RunStopped
from reviewproof.qualification import PlanError
from reviewproof.simulator import SimulatedClock

from uc4 import app, qualify, story
from uc4.agent import KitchenAgent
from uc4.desk import Desk
from uc4.reviewers import PROFILES, KitchenReviewer

#: The simulated weeks used by default.
SEED = 1


def clock_at(step: story.Step) -> SimulatedClock:
    day = story.DAY_BEFORE if step.day < 0 else story.DAYS[step.day]
    return SimulatedClock(app.at(day, step.hour, step.minute))


def log_position(run: app.Run) -> int:
    """How many entries the log holds now."""
    with closing(sqlite3.connect(f"file:{run.db.as_posix()}?mode=ro", uri=True)) as db:
        return db.execute("SELECT COUNT(*) FROM events").fetchone()[0]


def desk_for(run: app.Run, day: int, roster=()) -> Desk:
    return Desk(run.desk, roster=roster, day=day, position=lambda: log_position(run))


def week_orders(seed: int, per_day=story.PER_DAY) -> list[list[dict]]:
    """Each day's orders. The first of the pool belong to qualification sessions."""
    live = app.pool()[app.cases.SESSION_ITEMS :]
    if sum(per_day) > len(live):
        raise ValueError(f"only {len(live)} different orders exist, and none is used twice")
    random.Random(f"{seed}-orders").shuffle(live)
    days, start = [], 0
    for count in per_day:
        days.append(live[start : start + count])
        start += count
    return days


def intake(run: app.Run, step: story.Step, seed: int, per_day) -> None:
    clock = clock_at(step)
    with run.open_oversight(clock=clock) as oversight:
        roster = qualify.roster(oversight)
    if not roster:
        print("Nobody is qualified, so no order is sent to review.", file=sys.stderr)
        return
    desk = desk_for(run, step.day, roster)
    agent = KitchenAgent(run, desk, clock, random.Random(f"{seed}-intake-{step.day}"))
    first = sum(per_day[: step.day])
    for position, order in enumerate(week_orders(seed, per_day)[step.day]):
        clock.advance(20)
        run_id = order["order_ref"]
        desk.add_run(run_id)
        asyncio.run(agent.start(run_id, f"KIT-{first + position + 1:06d}", order))


def decide(oversight, desk: Desk, token, payload, reviewer_id, person, clock, position) -> bool:
    """Show one ticket and record its decision. The reviewer's qualification is checked
    before each, and False means nothing was done.
    """
    if not qualify.is_qualified(oversight, reviewer_id):
        return False
    oversight.shown(token, reviewer_id)
    clock.advance(person.seconds())
    decision, final = person.judge(payload, position)
    if not qualify.is_qualified(oversight, reviewer_id):
        return False
    oversight.decided(token, reviewer_id, decision, final_payload=final)
    # The same for every ticket, real or planted.
    if decision.value == "reject":
        status = oversight.settle(token)
    else:
        status = oversight.settle(token, final or payload)
    if final is not None:
        desk.keep_edit(status.key, payload, final)
    desk.mark_decided(token, reviewer_id)
    return True


def review(run: app.Run, step: story.Step, seed: int) -> None:
    desk = desk_for(run, step.day)
    clock = clock_at(step)
    with run.open_oversight(clock=clock) as oversight:
        roster = qualify.roster(oversight)
        desk.hand_over(roster)
        library = oversight.planted.all()
        for reviewer_id in roster:
            profile, hour = PROFILES[reviewer_id]
            start = app.at(story.DAYS[step.day], hour)
            if start > clock.now:
                clock.move_to(start)
            rng = random.Random(f"{seed}-review-{step.day}-{reviewer_id}")
            person = KitchenReviewer(reviewer_id, profile, library, rng, notes=run.decisions)
            waiting = desk.waiting_tickets(reviewer_id)
            rng.shuffle(waiting)  # never in the order things arrived
            for position, (token, payload) in enumerate(waiting):
                clock.advance(rng.uniform(2, 10))
                if not decide(
                    oversight, desk, token, payload, reviewer_id, person, clock, position
                ):
                    break


def resume(run: app.Run, step: story.Step, seed: int, write=None) -> list[str]:
    """Continue every paused run whose real order has been decided. Returns the runs that
    failed. **A failed run is never run again here:** a person must check what happened.
    """
    desk = desk_for(run, step.day)
    clock = clock_at(step)
    agent = KitchenAgent(run, desk, clock, random.Random(f"{seed}-resume-{step.day}"), write)
    failed = []
    for run_id in desk.paused_runs():
        clock.advance(5)
        try:
            outcome = asyncio.run(agent.resume(run_id))
        except (RunStopped, Exception) as error:  # RunStopped is not an Exception
            cause = error.__cause__ or error
            desk.end_run(run_id, "failed", type(cause).__name__)
            failed.append(run_id)
            continue
        if outcome == "finished":
            desk.end_run(run_id, "done")
    return failed


# ----------------------------------------------------------------- qualification and QA


def sit(run: app.Run, step: story.Step) -> None:
    clock = clock_at(step)
    with run.open_oversight(clock=clock) as oversight:
        plan = qualify.plan(step.session_set, step.slot, app.pool())
        result = qualify.sit(oversight, step.reviewer, plan, step.miss, step.false_rejects)
    detail = {
        "caught": result.caught,
        "false_rejects": result.false_rejects,
        "passed": result.passed,
    }
    _record_session(run, step, detail)


def retake(run: app.Run, step: story.Step) -> None:
    """A retake with a set the reviewer has sat, which ReviewProof must refuse."""
    with run.open_oversight(clock=clock_at(step)) as oversight:
        try:
            oversight.qualification().start(
                step.reviewer, qualify.plan(step.session_set, step.slot, app.pool())
            )
        except PlanError as error:
            _record_session(run, step, {"refused": str(error)})
            return
    raise RuntimeError("a retake with planted errors the reviewer has met was allowed")


def _record_session(run: app.Run, step: story.Step, detail: dict) -> None:
    desk_for(run, step.day).query(
        "INSERT INTO sessions VALUES (?, ?, ?, ?)",
        (step.label, step.reviewer, step.session_set, json.dumps(detail)),
    )


def _void(oversight, planted_error_id: str, reason: str) -> None:
    voids = oversight.voids()
    voids.request(
        planted_error_id,
        app.VOID_REQUESTER,
        reason,
        "Made up for the demonstration: found to be faulty.",
        "UC4-QR-1",
    )
    voids.confirm(planted_error_id, app.VOID_CONFIRMER)


def void_qualification(run: app.Run, step: story.Step) -> None:
    with run.open_oversight(clock=clock_at(step)) as oversight:
        _void(oversight, story.VOIDED_QUALIFICATION, "not_defective")
    _record_void(run, step, story.VOIDED_QUALIFICATION)


def released_and_decided(run: app.Run) -> list[str]:
    """Live planted errors with a decided copy, in order of ID."""
    decided = {t for (t,) in Desk(run.desk).query(
        "SELECT payload FROM tickets WHERE decided_by IS NOT NULL")}  # fmt: skip
    refs = {json.loads(payload)["order_ref"] for payload in decided}
    return sorted(
        data["planted_error_id"]
        for data in app.planted_files(app.LIVE_PLANTED)
        if data["payload"]["order_ref"] in refs
    )


def void_live(run: app.Run, step: story.Step) -> None:
    target = released_and_decided(run)[0]
    with run.open_oversight(clock=clock_at(step)) as oversight:
        _void(oversight, target, "more_than_one_defect")
    _record_void(run, step, target)


def _record_void(run: app.Run, step: story.Step, planted_error_id: str) -> None:
    desk_for(run, step.day).query("INSERT INTO voids VALUES (?, ?)", (step.label, planted_error_id))


def new_version(run: app.Run, step: story.Step) -> None:
    """Register prompt version 2, and update the one settings file with it at once: a new
    item submitted with the old file would record the old version again.
    """
    with run.open_oversight(clock=clock_at(step)) as oversight:
        oversight.register_system(prompt_version="2")
        run.write_prompt_version("1", "2")


def perform(run: app.Run, step: story.Step, seed: int, per_day=story.PER_DAY) -> int:
    """Do one step, then note everyone's status if the step could have changed it."""
    failed = []
    if step.kind == "intake":
        intake(run, step, seed, per_day)
    elif step.kind == "review":
        review(run, step, seed)
    elif step.kind == "resume":
        failed = resume(run, step, seed)
    else:
        {
            "sit": sit,
            "retake": retake,
            "void-qualification": void_qualification,
            "void-live": void_live,
            "new-version": new_version,
        }[step.kind](run, step)
    if step.label in story.EXPECTED_STATUSES:
        with run.open_oversight(clock=clock_at(step)) as oversight:
            found = qualify.statuses(oversight)
        for reviewer, status in found.items():
            desk_for(run, step.day).query(
                "INSERT INTO statuses VALUES (?, ?, ?)", (step.label, reviewer, status)
            )
    if failed:
        print(f"These runs failed and need a person: {', '.join(failed)}", file=sys.stderr)
        return 1
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Run one step of the story (made-up data).")
    parser.add_argument("step", choices=[s.label for s in story.STORY])
    parser.add_argument("folder")
    parser.add_argument("--seed", type=int, default=SEED)
    args = parser.parse_args(argv)
    run = app.Run(Path(args.folder))
    # Before any agent is built or run.
    app.refuse_other_computers(run.connections)
    Desk(run.desk).query("INSERT INTO steps VALUES (?, ?)", (args.step, os.getpid()))
    return perform(run, story.step(args.step), args.seed)


if __name__ == "__main__":
    raise SystemExit(main())

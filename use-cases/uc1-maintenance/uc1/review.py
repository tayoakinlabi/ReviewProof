"""A small terminal review screen, to try the flow by hand.

    python -m uc1.review runs/NAME [--requests N]

**Results from this measure nothing:** if you have seen the planted errors, you know them.

What the screen does so that planted items are not given away:

- it takes in every request before showing anything, then shows the tickets shuffled, so that
  items that arrived together cannot be told apart;
- it shows no total, because the number of tickets would reveal how many are planted;
- it answers every decision in the same words, whether or not anything was saved. It does not
  say how many work orders were saved.

It cannot stop you opening the pretend work-order file or the databases. A real reviewer must
not be able to.
"""

import argparse
import copy
import random
from collections.abc import Callable
from pathlib import Path

from reviewproof import Item, Oversight
from reviewproof.itemschema import ItemSchema

from uc1 import app, proposals
from uc1.reviewers import REQUEST_FIELDS

REVIEWER = "hand-trial"
LIST_SEPARATOR = ";"


def describe(payload: dict, show: Callable[[str], None]) -> None:
    show("")
    show("-" * 78)
    for name, value in payload.items():
        if name == "work_unit":
            show("  --- proposed by the AI ---")
        if isinstance(value, list):
            show(f"  {name}:")
            for entry in value:
                show(f"      - {entry}")
        else:
            show(f"  {name}: {value}")


def edit(payload: dict, schema: ItemSchema, ask, show) -> dict | None:
    """The proposal with the reviewer's changes, or None if nothing changed. The request's own
    fields are never offered.
    """
    show("Press Enter to keep a value. Separate list entries with ;")
    changed = copy.deepcopy(payload)
    for name, value in payload.items():
        if name in REQUEST_FIELDS:
            continue
        shown = f"{LIST_SEPARATOR} ".join(value) if isinstance(value, list) else value
        while True:
            typed = ask(f"{name} [{shown}]: ").strip()
            if not typed:
                break
            if isinstance(value, list):
                new = [part.strip() for part in typed.split(LIST_SEPARATOR) if part.strip()]
            elif isinstance(value, int):
                new = int(typed) if typed.isdigit() else typed
            else:
                new = typed
            problems = schema.property_errors(name, new, name)
            if not problems:
                changed[name] = new
                break
            show("  Not accepted: " + "; ".join(problems))
    return None if changed == payload else changed


def review(
    folder: Path,
    requests: int = 8,
    ask: Callable[[str], str] = input,
    show: Callable[[str], None] = print,
    seed: int | None = None,
    rng: random.Random | None = None,
) -> int:
    """Run one hand trial. Returns the number of decisions recorded. ``seed`` and ``rng`` are
    for tests: without them, nothing about the order can be predicted.
    """
    run = app.Run(folder)
    run.set_up()
    config = app.config()
    schema = ItemSchema.load(config.queues[app.QUEUE].item_schema)
    system = run.system()
    stream = proposals.Requests(
        app.planted_numbers(), seed if seed is not None else random.SystemRandom().randrange(2**32)
    )
    decided = 0
    with Oversight(config, app.QUEUE, run.db, run.planted_db, rng=rng) as oversight:
        tickets = []
        for number in range(1, requests + 1):
            item = Item(
                stream.next(proposals.WEEK[number % len(proposals.WEEK)]),
                target_id=f"WO-{number:05d}",
            )
            tickets += oversight.submit(item, REVIEWER)
        (rng or random.SystemRandom()).shuffle(tickets)
        show("Check each proposed work order against the rules (DESIGN.md, section 3).")
        for ticket in tickets:
            payload = dict(ticket.payload)
            oversight.shown(ticket.token, REVIEWER)
            describe(payload, show)
            final = None
            while True:
                choice = ask("[a]pprove, [e]dit, [r]eject or [q]uit: ").strip().lower()
                if choice in ("a", "r", "q"):
                    break
                if choice == "e":
                    final = edit(payload, schema, ask, show)
                    if final is not None:
                        break
                    show("Nothing changed. Choose again.")
            if choice == "q":
                break
            decision = {"a": "approve", "e": "edit", "r": "reject"}[choice]
            oversight.decided(ticket.token, REVIEWER, decision, final_payload=final)
            if decision != "reject":
                # The result is deliberately ignored: showing it would give planted items away.
                oversight.execute(ticket.token, final or payload, system.save)
            decided += 1
            show("Recorded.")
    show("")
    show(f"Decisions recorded: {decided}. They measure nothing if you know the planted errors.")
    return decided


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Review made-up work orders by hand.")
    parser.add_argument("folder", help="a new folder for this trial, such as runs/hand-1")
    parser.add_argument("--requests", type=int, default=8, help="default: %(default)s")
    args = parser.parse_args(argv)
    review(Path(args.folder), args.requests)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

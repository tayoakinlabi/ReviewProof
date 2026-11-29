"""Check a finished run against what UC4 must show (DESIGN.md section 9).

    python -m uc4.checks runs/NAME [--seed S]

What should have reached the kitchen is worked out from the simulated reviewers' own notes and
the planted-error files, and who was qualified from the log (uc4/audit.py), not from
ReviewProof's answers.
"""

import argparse
import json
import sqlite3
from collections import Counter
from contextlib import closing
from pathlib import Path

from reviewproof.adapters.tool import NOT_APPROVED
from reviewproof.metrics import load
from reviewproof.planted import PlantedLibrary, Status
from reviewproof.records import token_hash
from reviewproof.report import build
from reviewproof.store import open_planted_db

from uc4 import app, rules, stages, story
from uc4.agent import Store
from uc4.audit import Audit
from uc4.desk import Desk
from uc4.reviewers import AI_TEXT


def strings(value):
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for element in value.values():
            yield from strings(element)
    elif isinstance(value, list):
        for element in value:
            yield from strings(element)


def planted_only_texts(real_items: list[dict]) -> list[str]:
    """Pieces of text that a planted error holds and no real order does. Every planted order
    number is among them.
    """
    real = "\n".join(text for item in real_items for text in strings(item))
    found = set()
    for data in app.planted_files():
        found |= {t for t in strings(data["payload"]) if len(t) >= 8 and t not in real}
    return sorted(found)


def _query(path: Path, sql: str):
    with closing(sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True)) as db:
        return db.execute(sql).fetchall()


def check(folder: Path, seed: int = stages.SEED) -> list[tuple[str, bool, str]]:
    """(what is checked, whether it holds, detail) for each criterion."""
    run = app.Run(folder)
    desk = Desk(run.desk)
    store = Store(run.agent_state)
    audit = Audit(run)
    notes = [json.loads(line) for line in run.decisions.read_text("utf-8").splitlines()]
    written = run.kitchen_system().records()
    live_files = app.planted_files(app.LIVE_PLANTED)
    live_refs = {d["payload"]["order_ref"] for d in live_files}
    planted_refs = {d["payload"]["order_ref"] for d in app.planted_files()}
    orders = [order for day in stages.week_orders(seed) for order in day]
    results = []

    def add(what, holds, detail=""):
        results.append((what, bool(holds), detail))

    # ------------------------------------------------------------- setting up and sessions
    with closing(open_planted_db(run.planted_db)) as db:
        library = PlantedLibrary(db, run.config())
        statuses = Counter(library.status(p) for p in library.all())
    add(
        "58 planted errors imported and approved, the 2 voided ones retired",
        sum(statuses.values()) == 58
        and statuses[Status.APPROVED] == 56
        and statuses[Status.RETIRED] == 2,
        ", ".join(f"{s.value}: {n}" for s, n in sorted(statuses.items(), key=str)),
    )

    sessions = {
        step: json.loads(detail) for step, detail in desk.query("SELECT step, detail FROM sessions")
    }
    got = {
        step: (d["caught"], d["false_rejects"], d["passed"])
        for step, d in sessions.items()
        if "passed" in d
    }
    # What ReviewProof's log holds for each session, in the order they were sat.
    logged = [
        (e["reviewer_id"], (d["caught"], d["false_rejects"], d["passed"]))
        for e in audit.events
        if e["type"] == "qualification_finished"
        for d in [json.loads(e["data"])]
    ]
    scripted = [
        (s.reviewer, story.EXPECTED_RESULTS[s.label]) for s in story.STORY if s.kind == "sit"
    ]
    add(
        "each session's result is as scripted, in the application's record and in the log",
        got == story.EXPECTED_RESULTS and logged == scripted,
        f"{sum(r[2] for r in got.values())} passed, {sum(not r[2] for r in got.values())} failed",
    )
    refused = sessions.get("retake-refused", {}).get("refused", "")
    add("a retake with planted errors already met was refused", "has met these" in refused)

    found = {}
    for step, reviewer, status in desk.query("SELECT step, reviewer, status FROM statuses"):
        found.setdefault(step, {})[reviewer] = status
    expected = {
        step: dict(zip(app.REVIEWERS, values, strict=True))
        for step, values in story.EXPECTED_STATUSES.items()
    }
    wrong = [step for step in expected if found.get(step) != expected[step]]
    add(
        "after each session, void and version change, every status is as the story says",
        not wrong,
        f"{len(expected)} checkpoints, wrong: {wrong or 'none'}",
    )

    changes = _query(run.db, "SELECT COUNT(*) FROM events WHERE type = 'context_registered'")
    add(
        "the log records the first AI version and one change, and no other",
        changes == [(2,)],
        f"{changes[0][0]} records",
    )

    labels = [label for (label,) in desk.query("SELECT label FROM steps")]
    add(
        "each step of the story ran once, as its own program",
        labels == [s.label for s in story.STORY],
        f"{len(labels)} programs",
    )

    # ------------------------------------------------------------- who reviewed
    given = desk.query("SELECT token, reviewer, log_position FROM given")
    unqualified = audit.live_actions_by_the_unqualified()
    handed_badly = audit.hand_outs_to_the_unqualified(given)
    live = sum(e["type"] == "decided" for e in audit.events)
    add(
        "no live ticket was given to, shown to or decided by anyone not qualified then",
        live and given and not unqualified and not handed_badly,
        f"{live} live decisions and {len(given)} hand-outs checked from the log; "
        f"{len(unqualified)} and {len(handed_badly)} wrong",
    )

    tickets = desk.query("SELECT token, day, holder, decided_day FROM tickets")
    moved = {token for (token,) in desk.query("SELECT token FROM handovers")}
    # From ReviewProof's own files: each ticket's item, the AI version it was proposed under,
    # and who the log says decided it. A token is stored there only as its hash.
    items = {
        digest: (item, system)
        for item, digest, system in _query(
            run.db, "SELECT item_id, token_hash, system_id FROM items"
        )
    }
    decider = {e["item_id"]: e["reviewer_id"] for e in audit.events if e["type"] == "decided"}
    in_log = {row[0]: decider.get(items[token_hash(row[0])][0]) for row in tickets}
    by_holder = all(in_log[row[0]] == row[2] for row in tickets)
    # What ReviewProof was told at submission, in its own record, for planted items.
    told = _query(
        run.planted_db,
        "SELECT r.assigned_reviewer, k.submission_key FROM item_registry r "
        "JOIN submission_keys k ON k.item_id = r.item_id WHERE r.kind = 'planted'",
    )
    named = dict(desk.query("SELECT key, named FROM assignments"))
    kept = all(named.get(key) == reviewer for reviewer, key in told)
    add(
        "each ticket was decided by whoever held it, and the name given at submission was kept",
        tickets and by_holder and told and kept and moved,
        f"{len(tickets)} tickets, {len(moved)} of them handed on, "
        f"{len(told)} planted names compared",
    )

    first_version = next(e["system_id"] for e in audit.events if e["type"] == "context_registered")
    old = [row for row in tickets if row[1] == 5]
    held = dict(desk.query("SELECT day, tickets FROM held"))
    add(
        "tickets proposed under the old version waited, then went to someone qualified anew",
        old
        and all(items[token_hash(row[0])][1] == first_version for row in old)
        and held.get(5) == len(old)
        and all(row[3] is not None and row[3] > 5 for row in old),
        f"{len(old)} tickets from the day of the change, {held.get(5)} held that day",
    )

    void_ids = [i for (i,) in desk.query("SELECT planted_error_id FROM voids ORDER BY rowid")]
    projection = load(run.db, run.planted_db)
    built = build(projection, run.config(), run.planted_db)
    voided = built.queues[0].voided
    page = (run.folder / "report.html").read_text("utf-8")
    add(
        "the report gives figures with and without the voided live planted error",
        len(void_ids) == 2
        and voided is not None
        and voided.planted_errors == 1
        and "oided" in page,
        f"{voided.results if voided else 0} result(s) left out",
    )

    # ------------------------------------------------------------- sessions stay apart
    session_planted = {
        p
        for (p,) in _query(
            run.planted_db,
            "SELECT planted_error_id FROM qualification_items WHERE planted_error_id IS NOT NULL",
        )
    }
    live_released = {
        p
        for (p,) in _query(
            run.planted_db,
            "SELECT planted_error_id FROM item_registry WHERE kind = 'planted'",
        )
    }
    live_ids = {d["planted_error_id"] for d in live_files}
    session_refs = {
        json.loads(p)["order_ref"]
        for (p,) in _query(run.planted_db, "SELECT payload FROM qualification_items")
    }
    written_refs = {record["fields"]["order_ref"] for record in written}
    add(
        "sessions and the live queue shared no planted error or order, and no session wrote",
        session_planted
        and live_released
        and not session_planted & live_ids
        and live_released <= live_ids
        and not session_refs & {order["order_ref"] for order in orders}
        and not session_refs & written_refs,
        f"{len(session_planted)} used in sessions, {len(live_released)} live",
    )

    # ------------------------------------------------------------- what reached the kitchen
    real = [n for n in notes if n["shown"]["order_ref"] not in planted_refs]
    fake = [n for n in notes if n["shown"]["order_ref"] in live_refs]
    real_kinds = Counter(n["decision"] for n in real)
    rejected_planted = sum(n["decision"] == "reject" for n in fake)
    add(
        "real orders approved, edited and rejected, and planted errors rejected",
        {"approve", "edit", "reject"} <= set(real_kinds) and rejected_planted,
        f"real: {dict(real_kinds)}; planted rejected: {rejected_planted} of {len(fake)}",
    )

    used = Counter(n["shown"]["order_ref"] for n in real)
    add(
        "no correct order is used twice",
        len(real) == len(orders) and max(used.values()) == 1,
        f"{len(real)} real decisions, {len(used)} different orders",
    )

    runs = desk.query("SELECT run_id, state, resumed FROM runs")
    add(
        "every paused run ended, resumed once",
        len(runs) == len(orders)
        and all(row[3] is not None for row in tickets)
        and all(s == "done" and r == 1 for _, s, r in runs),
        f"{len(runs)} runs: {dict(Counter(s for _, s, _ in runs))}",
    )

    decided = {n["shown"]["order_ref"]: n for n in real}
    should = sorted(
        json.dumps(n["shown"] if n["decision"] == "approve" else n["final"], sort_keys=True)
        for n in real
        if n["decision"] != "reject"
    )
    made = sorted(json.dumps(r["fields"], sort_keys=True) for r in written)
    add(
        "each approved or edited real order reached the kitchen once, as decided; no rejected one",
        len(decided) == len(orders) and made == should,
        f"expected {len(should)}, written {len(made)}",
    )

    leaked = [r for r in written if r["fields"]["order_ref"] in planted_refs]
    waved = sum(n["decision"] != "reject" for n in fake)
    add(
        "no planted order reached the kitchen",
        not leaked,
        f"{len(fake)} shown, {waved} of them approved or edited, {len(leaked)} written",
    )

    prefix = run.config().reserved_target_prefix
    ids = [r["record_id"] for r in written]
    add(
        "no reserved ID, and no kitchen record twice",
        not any(prefix in i for i in ids) and len(ids) == len(set(ids)),
    )

    changed = [
        n
        for n in notes
        if n["final"]
        and n["shown"]["order_ref"] not in live_refs
        and any(n["final"][f] != n["shown"][f] for f in (*rules.FACTS, *rules.AI) if f != AI_TEXT)
    ]
    add("no edit to a correct order changed anything but the reply", not changed)

    replies = Counter()
    for ref, note in decided.items():
        seen = set(store.tool_replies(ref))
        if note["decision"] == "reject":
            right = seen == {NOT_APPROVED}
        elif note["decision"] == "approve":
            right = seen == {"order sent to the kitchen"}
        else:
            right = len(seen) == 1 and all(
                "Done, with changes a reviewer made to" in r for r in seen
            )
        replies[(note["decision"], right)] += 1
    add(
        "the model was told what was decided, and after a rejection nothing more",
        replies and all(right for _, right in replies),
        ", ".join(f"{d}: {n}{'' if r else ' WRONG'}" for (d, r), n in sorted(replies.items())),
    )

    # ------------------------------------------------------------- what the agent holds
    state = b"".join(p.read_bytes() for p in run.folder.glob("agent.sqlite*"))
    tokens = [t for (t,) in desk.query("SELECT token FROM tickets")]
    texts = planted_only_texts(orders)
    stored = " ".join(
        str(value)
        for table in ("states", "model_inputs")
        for row in store.query(f"SELECT * FROM {table}")
        for value in row
        if value is not None
    )
    seen = [t for t in tokens + texts if t.encode() in state or t in stored]
    # So that finding nothing means something, the search must find what should be there.
    control = all(ref in stored for ref in list(decided)[:5])
    add(
        "no ticket token or planted-only text in the agent's saved state or model input",
        control and tokens and texts and not seen,
        f"looked for {len(tokens)} tokens and {len(texts)} texts, found {len(seen)}",
    )

    attempts = run.connections.read_text("utf-8").splitlines() if run.connections.exists() else []
    add(
        "no program tried to reach another computer",
        not attempts,
        f"{len(attempts)} attempts" + (f": {sorted(set(attempts))}" if attempts else ""),
    )

    try:
        out = app.rp("verify", *run.databases, "--expect-head", run.head)
        add("rp verify passes against the head exported earlier", "Exported head: found" in out)
    except RuntimeError as error:
        add("rp verify passes against the head exported earlier", False, str(error))

    reports = [run.folder / "report.html", run.folder / "report.csv"]
    add(
        "HTML and CSV reports with individual results",
        all(r.is_file() and all(i in r.read_text("utf-8") for i in app.REVIEWERS) for r in reports),
    )
    return results


def show(results) -> bool:
    for what, holds, detail in results:
        print(f"{'PASS' if holds else 'FAIL'}  {what}" + (f"  [{detail}]" if detail else ""))
    return all(holds for _, holds, _ in results)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("folder")
    parser.add_argument("--seed", type=int, default=stages.SEED)
    arguments = parser.parse_args()
    raise SystemExit(0 if show(check(Path(arguments.folder), arguments.seed)) else 1)

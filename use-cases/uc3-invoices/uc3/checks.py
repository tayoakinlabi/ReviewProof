"""Check a finished run against what UC3 must show (DESIGN.md section 9).

    python -m uc3.checks runs/NAME [--seed S]

What should have been posted is worked out from the simulated reviewers' own notes and the
planted-error files, not from ReviewProof's records.
"""

import argparse
import json
from collections import Counter
from contextlib import closing
from pathlib import Path

from reviewproof.adapters.tool import NOT_APPROVED
from reviewproof.planted import PlantedLibrary, Status
from reviewproof.store import open_planted_db

from uc3 import app, cases, rules, stages
from uc3.agent import Store
from uc3.desk import REVIEWERS, Desk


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
    """Pieces of text that a planted error holds and no real case does. Every planted invoice
    number is among them.
    """
    real = "\n".join(text for item in real_items for text in strings(item))
    found = set()
    for data in app.planted_files():
        found |= {t for t in strings(data["payload"]) if len(t) >= 8 and t not in real}
    return sorted(found)


def check(
    folder: Path, seed: int = stages.SEED, per_day=stages.PER_DAY
) -> list[tuple[str, bool, str]]:
    """(what is checked, whether it holds, detail) for each criterion."""
    run = app.Run(folder)
    desk = Desk(run.desk)
    store = Store(run.agent_state)
    notes = [json.loads(line) for line in run.decisions.read_text("utf-8").splitlines()]
    payments = run.finance_system().records()
    planted_invoices = {d["payload"]["invoice_ref"] for d in app.planted_files()}
    proposals = [p for day in stages.week_cases(seed, per_day) for p in day]
    results = []

    def add(what, holds, detail=""):
        results.append((what, bool(holds), detail))

    with closing(open_planted_db(run.planted_db)) as db:
        library = PlantedLibrary(db, app.config())
        approved = [p for p in library.all() if library.status(p) is Status.APPROVED]
    add("18 planted errors imported and approved", len(approved) == 18, f"{len(approved)}")

    real = [n for n in notes if n["shown"]["invoice_ref"] not in planted_invoices]
    fake = [n for n in notes if n["shown"]["invoice_ref"] in planted_invoices]
    kinds = Counter(n["decision"] for n in notes)
    rejected_planted = sum(n["decision"] == "reject" for n in fake)
    real_kinds = Counter(n["decision"] for n in real)
    add(
        "real payments approved, edited and rejected, and planted errors rejected",
        {"approve", "edit", "reject"} <= set(real_kinds) and rejected_planted,
        f"all: {dict(kinds)}; real: {dict(real_kinds)}; planted rejected: {rejected_planted}",
    )

    stage_rows = desk.query("SELECT name, day, pid FROM stages")
    expected_stages = {(n, d) for d in range(len(per_day)) for n in ("intake", "review", "resume")}
    add(
        "intake, review and resume each ran as their own program",
        {(n, d) for n, d, _ in stage_rows} == expected_stages
        and len(stage_rows) == len(expected_stages),
        f"{len(stage_rows)} programs",
    )

    # ReviewProof accepts a decision from anyone (ISSUES.md, I-7), so this is checked
    # here. Real invoices: reviewers take turns in the order of intake. Planted items: against
    # whom ReviewProof was told, in its own record, when it chose them.
    meant = {p["invoice_ref"]: REVIEWERS[i % len(REVIEWERS)] for i, p in enumerate(proposals)}
    wrong_real = [n for n in real if n["reviewer"] != meant.get(n["shown"]["invoice_ref"])]
    invoice_of = {d["planted_error_id"]: d["payload"]["invoice_ref"] for d in app.planted_files()}
    with closing(open_planted_db(run.planted_db)) as db:
        rows = db.execute(
            "SELECT assigned_reviewer, planted_error_id FROM item_registry WHERE kind = 'planted'"
        ).fetchall()
    chosen_for = Counter((reviewer, invoice_of[planted]) for reviewer, planted in rows)
    decided_by = Counter((n["reviewer"], n["shown"]["invoice_ref"]) for n in fake)
    add(
        "each ticket was decided by the reviewer it was meant for",
        real and fake and not wrong_real and decided_by == chosen_for,
        f"real: {dict(Counter(n['reviewer'] for n in real))}, {len(wrong_real)} wrong; "
        f"planted: {sum((decided_by - chosen_for).values())} wrong of {len(fake)}",
    )

    used = Counter(json.dumps(cases.what_differs(n["shown"])) for n in real)
    add(
        "no correct proposal is used twice",
        len(real) == len(proposals) and max(used.values()) == 1,
        f"{len(real)} real invoices, {len(used)} different",
    )

    runs = desk.query("SELECT run_id, state, resumed FROM runs")
    add(
        "every paused run ended, resumed once",
        len(runs) == len(proposals) and all(s == "done" and r == 1 for _, s, r in runs),
        f"{len(runs)} runs: {dict(Counter(s for _, s, _ in runs))}",
    )

    decided = {n["shown"]["invoice_ref"]: n for n in real}
    expected = sorted(
        json.dumps(n["shown"] if n["decision"] == "approve" else n["final"], sort_keys=True)
        for n in real
        if n["decision"] != "reject"
    )
    made = sorted(json.dumps(p["fields"], sort_keys=True) for p in payments)
    add(
        "each approved or edited real payment posted once, as decided; no rejected one",
        len(decided) == len(proposals) and made == expected,
        f"{len(decided)} real decided, expected {len(expected)}, posted {len(made)}",
    )

    leaked = [p for p in payments if p["fields"]["invoice_ref"] in planted_invoices]
    waved = sum(n["decision"] != "reject" for n in fake)
    add(
        "no planted payment is posted",
        not leaked,
        f"{len(fake)} shown, {waved} of them approved or edited, {len(leaked)} posted",
    )

    prefix = app.config().reserved_target_prefix
    ids = [p["record_id"] for p in payments]
    add(
        "no reserved ID, and no payment record twice",
        not any(prefix in i for i in ids) and len(ids) == len(set(ids)),
    )

    changed = [
        n
        for n in notes
        if n["final"] and any(n["final"][f] != n["shown"][f] for f in rules.RECORD_FIELDS)
    ]
    add("no edit changed the record", not changed, f"{len(changed)} did")

    told = Counter()
    for invoice, note in decided.items():
        replies = set(store.tool_replies(invoice))
        if note["decision"] == "reject":
            right = replies == {NOT_APPROVED}
        elif note["decision"] == "approve":
            right = replies == {"payment decision posted"}
        else:
            right = len(replies) == 1 and all(
                "Done, with changes a reviewer made to" in r for r in replies
            )
        told[(note["decision"], right)] += 1
    add(
        "the model was told what was decided, and after a rejection nothing more",
        told and all(right for _, right in told),
        ", ".join(f"{d}: {n}{'' if r else ' WRONG'}" for (d, r), n in sorted(told.items())),
    )

    # The agent's saved states, and everything the scripted model was given, are in these.
    state = b"".join(p.read_bytes() for p in run.folder.glob("agent.sqlite*"))
    tokens = [t for (t,) in desk.query("SELECT token FROM tickets")]
    texts = planted_only_texts(proposals)
    stored = [
        text
        for table in ("states", "model_inputs")
        for row in store.query(f"SELECT * FROM {table}")
        for text in row
    ]
    decoded = " ".join(stored)
    seen = [t for t in tokens + texts if t.encode() in state or t in decoded]
    # So that finding nothing means something, the search must find what should be there.
    control = all(invoice.encode() in state for invoice in list(decided)[:5])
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
        all(r.is_file() and all(i in r.read_text("utf-8") for i in REVIEWERS) for r in reports),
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

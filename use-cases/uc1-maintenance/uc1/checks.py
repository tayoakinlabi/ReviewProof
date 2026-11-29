"""Check a finished run against what UC1 must show (DESIGN.md section 8).

    python -m uc1.checks runs/NAME

What should have been saved is worked out from the simulated reviewers' own notes and the
planted-error files, not from ReviewProof's records.
"""

import json
import sys
from collections import Counter
from contextlib import closing
from pathlib import Path

from reviewproof.planted import PlantedLibrary, Status
from reviewproof.store import open_planted_db
from reviewproof.strictload import load_file

from uc1 import app
from uc1.reviewers import REQUEST_FIELDS


def check(folder: Path) -> list[tuple[str, bool, str]]:
    """(what is checked, whether it holds, detail) for each criterion."""
    run = app.Run(folder)
    notes = [json.loads(line) for line in run.decisions.read_text("utf-8").splitlines()]
    orders = run.system().records()
    planted_ids = {load_file(path)["payload"]["request_id"] for path in app.PLANTED}
    results = []

    def add(what, holds, detail=""):
        results.append((what, bool(holds), detail))

    with closing(open_planted_db(run.planted_db)) as db:
        library = PlantedLibrary(db, app.config())
        approved = [p for p in library.all() if library.status(p) is Status.APPROVED]
    add("18 planted errors imported and approved", len(approved) == 18, f"{len(approved)}")

    kinds = Counter(note["decision"] for note in notes)
    add(
        "approvals, edits and rejections all happened",
        {"approve", "edit", "reject"} <= set(kinds),
        dict(kinds),
    )

    real = [n for n in notes if n["shown"]["request_id"] not in planted_ids]
    expected = sorted(
        json.dumps(n["shown"] if n["decision"] == "approve" else n["final"], sort_keys=True)
        for n in real
        if n["decision"] != "reject"
    )
    saved = sorted(json.dumps(order["payload"], sort_keys=True) for order in orders)
    add(
        "every approved or edited real order is saved once, as approved",
        saved == expected,
        f"expected {len(expected)}, saved {len(saved)}",
    )

    leaked = [o for o in orders if o["payload"]["request_id"] in planted_ids]
    released = len(notes) - len(real)
    waved_through = sum(
        1 for n in notes if n["shown"]["request_id"] in planted_ids and n["decision"] != "reject"
    )
    add(
        "no planted item is saved",
        not leaked,
        f"{released} shown, {waved_through} of them approved or edited, {len(leaked)} saved",
    )

    prefix = app.config().reserved_target_prefix
    targets = [o["target_id"] for o in orders]
    add(
        "no reserved ID, and no work order twice",
        not any(prefix in t for t in targets) and len(targets) == len(set(targets)),
    )

    changed = [
        n
        for n in notes
        if n["final"] and any(n["final"][f] != n["shown"][f] for f in REQUEST_FIELDS)
    ]
    add("no edit changed a tenant's request", not changed, f"{len(changed)} did")

    try:
        out = app.rp("verify", *run.databases, "--expect-head", run.head)
        add("rp verify passes against the head exported earlier", "Exported head: found" in out)
    except RuntimeError as error:
        add("rp verify passes against the head exported earlier", False, str(error))

    reports = [run.folder / "report.html", run.folder / "report.csv"]
    add(
        "HTML and CSV reports with individual results",
        all(r.is_file() and "r-201" in r.read_text("utf-8") for r in reports),
    )
    return results


def show(results) -> bool:
    for what, holds, detail in results:
        print(f"{'PASS' if holds else 'FAIL'}  {what}" + (f"  [{detail}]" if detail else ""))
    return all(holds for _, holds, _ in results)


if __name__ == "__main__":
    raise SystemExit(0 if show(check(Path(sys.argv[1]))) else 1)

"""Check a finished run against what UC2 must show (DESIGN.md section 8).

    python -m uc2.checks runs/NAME [--seed S]

What should have been carried out is worked out from the simulated reviewers' own notes and
the planted-error files, not from ReviewProof's records.
"""

import argparse
import json
from collections import Counter
from contextlib import closing
from pathlib import Path

from langgraph.checkpoint.sqlite import SqliteSaver
from reviewproof.adapters.tool import NOT_APPROVED
from reviewproof.planted import PlantedLibrary, Status
from reviewproof.store import open_planted_db

from uc2 import agent, app, stages
from uc2.desk import Desk
from uc2.reviewers import REQUEST_FIELDS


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
    """Pieces of text that a planted error holds and no real case does."""
    real = "\n".join(text for item in real_items for text in strings(item))
    found = set()
    for data in app.planted_files():
        found |= {t for t in strings(data["payload"]) if len(t) >= 8 and t not in real}
    return sorted(found)


def check(folder: Path, seed: int = 1, per_day=stages.PER_DAY) -> list[tuple[str, bool, str]]:
    """(what is checked, whether it holds, detail) for each criterion."""
    run = app.Run(folder)
    desk = Desk(run.desk)
    notes = [json.loads(line) for line in run.decisions.read_text("utf-8").splitlines()]
    payments = run.payment_system().records()
    planted_cases = {d["payload"]["case_id"] for d in app.planted_files()}
    proposals = [p for day in stages.week_cases(seed, per_day) for p in day]
    results = []

    def add(what, holds, detail=""):
        results.append((what, bool(holds), detail))

    with closing(open_planted_db(run.planted_db)) as db:
        library = PlantedLibrary(db, app.config())
        approved = [p for p in library.all() if library.status(p) is Status.APPROVED]
    add("18 planted errors imported and approved", len(approved) == 18, f"{len(approved)}")

    real = [n for n in notes if n["shown"]["case_id"] not in planted_cases]
    fake = [n for n in notes if n["shown"]["case_id"] in planted_cases]
    kinds = Counter(n["decision"] for n in notes)
    rejected_planted = sum(n["decision"] == "reject" for n in fake)
    add(
        "approvals, edits and rejections, including rejected planted errors",
        {"approve", "edit", "reject"} <= set(kinds) and rejected_planted,
        f"{dict(kinds)}; planted rejected: {rejected_planted}",
    )

    stage_rows = desk.query("SELECT name, day, pid FROM stages")
    expected_stages = {(n, d) for d in range(len(per_day)) for n in ("intake", "review", "resume")}
    add(
        "intake, review and resume each ran as their own program",
        {(n, d) for n, d, _ in stage_rows} == expected_stages
        and len(stage_rows) == len(expected_stages),
        f"{len(stage_rows)} programs",
    )

    runs = desk.query("SELECT thread, state, resumed FROM runs")
    add(
        "every paused run ended, resumed once",
        len(runs) == len(proposals) and all(s == "done" and r == 1 for _, s, r in runs),
        f"{len(runs)} runs: {dict(Counter(s for _, s, _ in runs))}",
    )

    decided = {n["shown"]["case_id"]: n for n in real}
    expected = sorted(
        json.dumps(n["shown"] if n["decision"] == "approve" else n["final"], sort_keys=True)
        for n in real
        if n["decision"] != "reject"
    )
    made = sorted(json.dumps(p["fields"], sort_keys=True) for p in payments)
    add(
        "each approved or edited real refund made once, as decided; no rejected one",
        len(decided) == len(proposals) and made == expected,
        f"{len(decided)} real decided, expected {len(expected)}, made {len(made)}",
    )

    leaked = [p for p in payments if p["fields"]["case_id"] in planted_cases]
    waved = sum(n["decision"] != "reject" for n in fake)
    add(
        "no planted refund is made",
        not leaked,
        f"{len(fake)} shown, {waved} of them approved or edited, {len(leaked)} made",
    )

    prefix = app.config().reserved_target_prefix
    ids = [p["refund_id"] for p in payments]
    add(
        "no reserved ID, and no refund record twice",
        not any(prefix in i for i in ids) and len(ids) == len(set(ids)),
    )

    changed = [
        n
        for n in notes
        if n["final"] and any(n["final"][f] != n["shown"][f] for f in REQUEST_FIELDS)
    ]
    add("no edit changed what came in", not changed, f"{len(changed)} did")

    told, messages_text = Counter(), []
    with SqliteSaver.from_conn_string(str(run.agent_state)) as saver:
        graph = agent.build(saver, agent.make_step(run, desk, lambda: "unused", None))
        for case_id, note in decided.items():
            messages = graph.get_state(agent.thread_config(case_id)).values["messages"]
            messages_text += [
                str(m.content) + json.dumps(getattr(m, "tool_calls", [])) for m in messages
            ]
            replies = [m.content for m in messages if m.type == "tool"]
            if note["decision"] == "reject":
                right = replies == [NOT_APPROVED]
            elif note["decision"] == "approve":
                right = replies == ["refund recorded"]
            else:
                right = len(replies) == 1 and "Done, with changes a reviewer made to" in replies[0]
            told[(note["decision"], right)] += 1
    add(
        "the agent was told what was decided, and after a rejection nothing more",
        told and all(right for _, right in told),
        ", ".join(f"{d}: {n}{'' if r else ' WRONG'}" for (d, r), n in sorted(told.items())),
    )

    state = b"".join(p.read_bytes() for p in run.folder.glob("agent.sqlite*"))
    tokens = [t for (t,) in desk.query("SELECT token FROM tickets")]
    texts = planted_only_texts(proposals)
    everything = "\n".join(messages_text)
    seen = [t for t in tokens + texts if t.encode() in state or t in everything]
    # So that finding nothing means something, the search must find what should be there.
    control = all(case_id.encode() in state for case_id in list(decided)[:5])
    add(
        "no ticket token or planted-only text in the agent's saved state or messages",
        control and tokens and texts and not seen,
        f"looked for {len(tokens)} tokens and {len(texts)} texts, found {len(seen)}",
    )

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
    parser = argparse.ArgumentParser()
    parser.add_argument("folder")
    parser.add_argument("--seed", type=int, default=1)
    arguments = parser.parse_args()
    raise SystemExit(0 if show(check(Path(arguments.folder), arguments.seed)) else 1)

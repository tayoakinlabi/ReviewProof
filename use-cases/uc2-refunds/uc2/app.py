"""The host application: a pretend payment system, the run's files, and setup."""

import dataclasses
import json
import os
import subprocess
import sys
from collections.abc import Mapping
from datetime import datetime, timezone
from pathlib import Path

from reviewproof.config import load_config
from reviewproof.strictload import load_file

PROJECT = Path(__file__).resolve().parents[1]
SETTINGS = PROJECT / "reviewproof.yaml"
PLANTED = sorted((PROJECT / "planted").glob("*.yaml"))
QUEUE = "refunds"
#: A second ID, because the software requires an approver other than the author. **If one
#: person does everything, no independent approval has happened.** See README.md.
APPROVER = "uc2-approver"
#: Any of these, set to anything but "false" or "0", turns LangSmith tracing on or may do.
TRACING = ("LANGSMITH_TRACING", "LANGSMITH_TRACING_V2", "LANGCHAIN_TRACING", "LANGCHAIN_TRACING_V2")


def refuse_tracing(environment: Mapping[str, str] = os.environ) -> None:
    """Tracing would send data about runs to LangSmith, so nothing runs with it on."""
    on = [n for n in TRACING if environment.get(n, "").strip().lower() not in ("", "false", "0")]
    if on:
        raise SystemExit(
            f"LangSmith tracing is turned on ({', '.join(on)}). It would send run data away, "
            "so nothing was started. Unset it first."
        )


def config(planted_rate: float | None = None):
    loaded = load_config(SETTINGS)
    if planted_rate is None:
        return loaded
    queue = dataclasses.replace(loaded.queues[QUEUE], planted_rate_override=planted_rate)
    return dataclasses.replace(loaded, queues={QUEUE: queue})


def planted_files() -> list[dict]:
    return [load_file(path) for path in PLANTED]


def taken_numbers() -> tuple[set[int], set[int]]:
    """Case and order numbers that planted errors use, including orders they mention."""
    cases, orders = set(), set()
    for data in planted_files():
        payload = data["payload"]
        cases.add(int(payload["case_id"].rsplit("-", 1)[1]))
        for text in (payload["order_id"], payload["refund_order_id"], payload["customer_message"]):
            for part in text.split("ORD-")[1:]:
                orders.add(int(part[:6]))
    return cases, orders


def at(day: str, hour: int) -> datetime:
    return datetime.fromisoformat(day).replace(hour=hour, tzinfo=timezone.utc)


class PaymentSystem:
    """The pretend target system: one line of JSON for each refund decision carried out."""

    def __init__(self, path: Path, reserved_prefix: str):
        self.path = Path(path)
        self._reserved = reserved_prefix.casefold()

    def records(self) -> list[dict]:
        if not self.path.exists():
            return []
        return [json.loads(line) for line in self.path.read_text(encoding="utf-8").splitlines()]

    def issue_refund(self, refund_id: str, **fields) -> str:
        """The write function ReviewProof's guard calls. It also refuses planted errors'
        reserved IDs itself, as a second barrier, and never carries out one record twice.
        """
        if self._reserved in refund_id.casefold():
            raise PermissionError("reserved refund number")
        if any(record["refund_id"] == refund_id for record in self.records()):
            raise ValueError(f"refund record {refund_id} already exists")
        line = json.dumps({"refund_id": refund_id, "fields": fields}, ensure_ascii=False)
        with self.path.open("a", encoding="utf-8", newline="\n") as file:
            file.write(line + "\n")
        return "refund recorded"


def rp(*arguments) -> str:
    """Run the installed ``rp`` command, as an operator would. Fails loudly."""
    command = Path(sys.executable).with_name("rp.exe" if sys.platform == "win32" else "rp")
    done = subprocess.run(
        [str(command), *map(str, arguments)], capture_output=True, text=True, encoding="utf-8"
    )
    if done.returncode != 0:
        raise RuntimeError(
            f"rp {' '.join(map(str, arguments[:2]))} exited {done.returncode}: "
            f"{done.stdout}{done.stderr}"
        )
    return done.stdout


class Run:
    """The files of one run. A new run needs a new folder, so no earlier one is changed."""

    def __init__(self, folder: Path):
        self.folder = Path(folder)
        self.db = self.folder / "oversight.db"
        self.planted_db = self.folder / "planted.db"
        self.agent_state = self.folder / "agent.sqlite"
        self.desk = self.folder / "desk.sqlite"
        self.payments = self.folder / "payments.jsonl"
        self.decisions = self.folder / "simulated-decisions.jsonl"
        self.head = self.folder / "head.json"

    @property
    def databases(self):
        return ["--db", self.db, "--planted", self.planted_db]

    def payment_system(self) -> PaymentSystem:
        return PaymentSystem(self.payments, config().reserved_target_prefix)

    def set_up(self) -> None:
        """Create the databases, then import and approve the planted errors, with ``rp``."""
        self.folder.mkdir(parents=True, exist_ok=False)
        rp("init", *self.databases)
        settings = ["--config", SETTINGS, "--planted", self.planted_db]
        rp("plant", "import", *settings, *PLANTED)
        for data in planted_files():
            rp("plant", "approve", *settings, "--approver", APPROVER, data["planted_error_id"])

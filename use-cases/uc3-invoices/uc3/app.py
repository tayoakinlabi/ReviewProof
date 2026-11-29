"""The host application: a pretend finance system, the run's files, setup, and what keeps the
run on this computer.
"""

import dataclasses
import ipaddress
import json
import os
import re
import socket
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

from reviewproof.config import load_config
from reviewproof.strictload import load_file

PROJECT = Path(__file__).resolve().parents[1]
SETTINGS = PROJECT / "reviewproof.yaml"
EXPORT = PROJECT / "export.json"
PLANTED = sorted((PROJECT / "planted").glob("*.yaml"))
QUEUE = "freight-invoices"
#: A second ID, because the software requires an approver other than the author. **If one
#: person does everything, no independent approval has happened.** See README.md.
APPROVER = "uc3-approver"
#: Where a refused connection is recorded, in a run's folder.
CONNECTIONS = "connections.log"


def turn_tracing_off() -> None:
    """**By default the OpenAI Agents SDK sends traces, with tool inputs, to OpenAI.** This is
    called before any agent is built or run, and both settings are made.
    """
    os.environ["OPENAI_AGENTS_DISABLE_TRACING"] = "1"
    from agents import set_tracing_disabled

    set_tracing_disabled(True)


def _is_this_computer(host) -> bool:
    if host in (None, "", "localhost"):
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


class NetworkRefused(OSError):
    pass


def refuse_other_computers(log: Path) -> None:
    """A second barrier, for this whole program: refuse, and record in ``log``, every name
    lookup and connection through Python's ``socket`` module that is not for this computer.
    Loopback stays open: on Windows, Python connects to itself to run the SDK. **It does not
    see every way a program can reach a network,** and a proxy on this computer would pass.
    """

    def refuse(host) -> None:
        with Path(log).open("a", encoding="utf-8", newline="\n") as file:
            file.write(f"{host}\n")
        raise NetworkRefused(f"UC3 allows no connection to {host}")

    connect, connect_ex = socket.socket.connect, socket.socket.connect_ex
    lookup = socket.getaddrinfo

    def check(address) -> None:
        if isinstance(address, tuple) and not _is_this_computer(address[0]):
            refuse(address[0])

    def guarded_connect(self, address):
        check(address)
        return connect(self, address)

    def guarded_connect_ex(self, address):
        check(address)
        return connect_ex(self, address)

    def guarded_lookup(host, *arguments, **keywords):
        name = host.decode() if isinstance(host, bytes) else host
        if not _is_this_computer(name):
            refuse(name)
        return lookup(host, *arguments, **keywords)

    socket.socket.connect = guarded_connect
    socket.socket.connect_ex = guarded_connect_ex
    socket.getaddrinfo = guarded_lookup


def config(planted_rate: float | None = None):
    loaded = load_config(SETTINGS)
    if planted_rate is None:
        return loaded
    queue = dataclasses.replace(loaded.queues[QUEUE], planted_rate_override=planted_rate)
    return dataclasses.replace(loaded, queues={QUEUE: queue})


def planted_files() -> list[dict]:
    return [load_file(path) for path in PLANTED]


def taken_numbers() -> set[int]:
    """Invoice and shipment numbers that planted errors or the export use, including shipments
    they only mention. The made-up business never issues them to a real case.
    """
    text = EXPORT.read_text(encoding="utf-8") + "".join(
        path.read_text(encoding="utf-8") for path in PLANTED
    )
    return {int(number) for number in re.findall(r"(?:INV|SHP)-(\d{6})", text)}


def at(day: str, hour: int) -> datetime:
    return datetime.fromisoformat(day).replace(hour=hour, tzinfo=timezone.utc)


class FinanceSystem:
    """The pretend target system: one line of JSON for each payment decision posted."""

    def __init__(self, path: Path, reserved_prefix: str):
        self.path = Path(path)
        self._reserved = reserved_prefix.casefold()

    def records(self) -> list[dict]:
        if not self.path.exists():
            return []
        return [json.loads(line) for line in self.path.read_text(encoding="utf-8").splitlines()]

    def post_payment(self, record_id: str, **fields) -> str:
        """The write function ReviewProof's guard calls. It also refuses planted errors'
        reserved IDs itself, as a second barrier, and never posts one record twice.
        """
        if self._reserved in record_id.casefold():
            raise PermissionError("reserved payment number")
        if any(record["record_id"] == record_id for record in self.records()):
            raise ValueError(f"payment record {record_id} already exists")
        line = json.dumps({"record_id": record_id, "fields": fields}, ensure_ascii=False)
        with self.path.open("a", encoding="utf-8", newline="\n") as file:
            file.write(line + "\n")
        return "payment decision posted"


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
        self.connections = self.folder / CONNECTIONS
        self.head = self.folder / "head.json"

    @property
    def databases(self):
        return ["--db", self.db, "--planted", self.planted_db]

    def finance_system(self) -> FinanceSystem:
        return FinanceSystem(self.payments, config().reserved_target_prefix)

    def set_up(self) -> None:
        """Create the databases, then import and approve the planted errors, with ``rp``."""
        self.folder.mkdir(parents=True, exist_ok=False)
        rp("init", *self.databases)
        settings = ["--config", SETTINGS, "--planted", self.planted_db]
        rp("plant", "import", *settings, *PLANTED)
        for data in planted_files():
            rp("plant", "approve", *settings, "--approver", APPROVER, data["planted_error_id"])

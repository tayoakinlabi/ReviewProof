"""The host application: a run's files, the one way ReviewProof is opened, a pretend kitchen
system, setup, and what keeps the run on this computer.
"""

import dataclasses
import ipaddress
import json
import shutil
import socket
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path

from reviewproof import Oversight
from reviewproof.config import load_config
from reviewproof.planted import PlantedLibrary
from reviewproof.store import open_planted_db
from reviewproof.strictload import load_file

from uc4 import cases

PROJECT = Path(__file__).resolve().parents[1]
SETTINGS_NAME = "reviewproof.yaml"
SCHEMA_NAME = "item.schema.json"
LIVE_PLANTED = sorted((PROJECT / "planted" / "live").glob("*.yaml"))
QUALIFICATION_PLANTED = sorted((PROJECT / "planted" / "qualification").glob("*.yaml"))
PLANTED = [*LIVE_PLANTED, *QUALIFICATION_PLANTED]
QUEUE = "kitchen-orders"
REVIEWERS = ("r-401", "r-402", "r-403")
#: Further IDs, because the software requires people other than the author. **If one person
#: does everything, no independent approval or void has happened.** See README.md.
APPROVER = "uc4-approver"
VOID_REQUESTER = "uc4-qa-2"
VOID_CONFIRMER = "uc4-qa-3"
#: Where a refused connection is recorded, in a run's folder.
CONNECTIONS = "connections.log"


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
    """A barrier for this whole program: refuse, and record in ``log``, every name lookup and
    connection through Python's ``socket`` module that is not for this computer. Loopback stays
    open: on Windows, Python connects to itself to run the agent library. **It does not see
    every way a program can reach a network,** and a proxy on this computer would pass.
    """

    def refuse(host) -> None:
        with Path(log).open("a", encoding="utf-8", newline="\n") as file:
            file.write(f"{host}\n")
        raise NetworkRefused(f"UC4 allows no connection to {host}")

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


def planted_files(paths=None) -> list[dict]:
    return [load_file(path) for path in (PLANTED if paths is None else paths)]


def taken() -> tuple[set[int], set[tuple]]:
    """Order numbers and cases that planted errors hold, and the correct example. The made-up
    booking system never issues them to a real order.
    """
    held = [data["payload"] for data in planted_files()]
    held.append(json.loads((PROJECT / "correct-example.json").read_text(encoding="utf-8")))
    return (
        {int(item["order_ref"][3:]) for item in held},
        {cases.what_differs(item) for item in held},
    )


def pool() -> list[dict]:
    return cases.pool(*taken())


def at(day: str, hour: int, minute: int = 0) -> datetime:
    return datetime.fromisoformat(day).replace(hour=hour, minute=minute, tzinfo=UTC)


class KitchenSystem:
    """The pretend target system: one line of JSON for each order sent to the kitchen."""

    def __init__(self, path: Path, reserved_prefix: str):
        self.path = Path(path)
        self._reserved = reserved_prefix.casefold()

    def records(self) -> list[dict]:
        if not self.path.exists():
            return []
        return [json.loads(line) for line in self.path.read_text(encoding="utf-8").splitlines()]

    def send_order(self, record_id: str, **fields) -> str:
        """The write function ReviewProof's guard calls. It also refuses planted errors'
        reserved IDs itself, as a second barrier, and never writes one record twice.
        """
        if self._reserved in record_id.casefold():
            raise PermissionError("reserved kitchen record number")
        if any(record["record_id"] == record_id for record in self.records()):
            raise ValueError(f"kitchen record {record_id} already exists")
        line = json.dumps({"record_id": record_id, "fields": fields}, ensure_ascii=False)
        with self.path.open("a", encoding="utf-8", newline="\n") as file:
            file.write(line + "\n")
        return "order sent to the kitchen"


def rp(*arguments) -> str:
    """Run the installed ``rp`` command, as an operator would. Fails loudly.

    The application itself uses it only for commands that open no Oversight. In 0.2.0 any
    command that did could record a change of AI version (ISSUES.md, Q-1).
    """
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
    """The files of one run. A new run needs a new folder, so no earlier one is changed. The
    run has **its own copy of the settings,** which the change of version rewrites.
    """

    def __init__(self, folder: Path):
        self.folder = Path(folder)
        self.settings = self.folder / SETTINGS_NAME
        self.db = self.folder / "oversight.db"
        self.planted_db = self.folder / "planted.db"
        self.agent_state = self.folder / "agent.sqlite"
        self.desk = self.folder / "desk.sqlite"
        self.kitchen = self.folder / "kitchen.jsonl"
        self.decisions = self.folder / "simulated-decisions.jsonl"
        self.connections = self.folder / CONNECTIONS
        self.head = self.folder / "head.json"

    @property
    def databases(self):
        return ["--db", self.db, "--planted", self.planted_db]

    def config(self, planted_rate: float | None = None):
        loaded = load_config(self.settings)
        if planted_rate is None:
            return loaded
        queue = dataclasses.replace(loaded.queues[QUEUE], planted_rate_override=planted_rate)
        return dataclasses.replace(loaded, queues={QUEUE: queue})

    def open_oversight(self, *, clock=None, rng=None, planted_rate=None) -> Oversight:
        """**The one place ReviewProof is opened.** It always reads this run's settings file
        afresh. A process with another AI version's settings is told that nobody is qualified,
        and a new item it submits records its version (ISSUES.md, Q-1).
        """
        arguments = {} if clock is None else {"clock": clock}
        return Oversight(
            self.config(planted_rate), QUEUE, self.db, self.planted_db, rng=rng, **arguments
        )

    def write_prompt_version(self, old: str, new: str) -> None:
        text = self.settings.read_text(encoding="utf-8")
        before, after = f'prompt_version: "{old}"', f'prompt_version: "{new}"'
        if text.count(before) != 1:
            raise ValueError(f"the settings do not say prompt version {old}")
        self.settings.write_text(text.replace(before, after), encoding="utf-8", newline="\n")

    def kitchen_system(self) -> KitchenSystem:
        return KitchenSystem(self.kitchen, self.config().reserved_target_prefix)

    def set_up(self) -> None:
        """Create the databases, import the planted errors with ``rp``, and approve them."""
        self.folder.mkdir(parents=True, exist_ok=False)
        for name in (SETTINGS_NAME, SCHEMA_NAME):
            shutil.copy(PROJECT / name, self.folder / name)
        rp("init", *self.databases)
        rp("plant", "import", "--config", self.settings, "--planted", self.planted_db, *PLANTED)
        database = open_planted_db(self.planted_db)
        try:
            library = PlantedLibrary(database, self.config())
            for data in planted_files():
                library.approve(data["planted_error_id"], APPROVER)
        finally:
            database.close()

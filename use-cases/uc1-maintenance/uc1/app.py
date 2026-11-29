"""The host application: a pretend work-order system, and setting up ReviewProof for it."""

import json
import subprocess
import sys
from pathlib import Path

from reviewproof.config import load_config
from reviewproof.strictload import load_file

PROJECT = Path(__file__).resolve().parents[1]
SETTINGS = PROJECT / "reviewproof.yaml"
PLANTED = sorted((PROJECT / "planted").glob("*.yaml"))
QUEUE = "work-orders"
#: A second ID, because the software requires an approver other than the author. **If one
#: person does everything, no independent approval has happened.** See README.md.
APPROVER = "uc1-approver"


def config():
    return load_config(SETTINGS)


def planted_numbers() -> set[int]:
    return {int(load_file(path)["payload"]["request_id"].rsplit("-", 1)[1]) for path in PLANTED}


class WorkOrderSystem:
    """The pretend target system: one line of JSON for each work order saved."""

    def __init__(self, path: Path, reserved_prefix: str):
        self.path = Path(path)
        self._reserved = reserved_prefix.casefold()

    def records(self) -> list[dict]:
        if not self.path.exists():
            return []
        return [json.loads(line) for line in self.path.read_text(encoding="utf-8").splitlines()]

    def save(self, target_id: str, payload: dict) -> None:
        """The writer ReviewProof's guard calls. It also refuses planted errors' reserved IDs
        itself, as a second barrier, and never saves one work order twice.
        """
        if self._reserved in target_id.casefold():
            raise PermissionError("reserved work-order number")
        if any(record["target_id"] == target_id for record in self.records()):
            raise ValueError(f"work order {target_id} already exists")
        line = json.dumps({"target_id": target_id, "payload": dict(payload)}, ensure_ascii=False)
        with self.path.open("a", encoding="utf-8", newline="\n") as file:
            file.write(line + "\n")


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
    """The files of one run. The folder must be new, so that no earlier run is changed."""

    def __init__(self, folder: Path):
        self.folder = Path(folder)
        self.db = self.folder / "oversight.db"
        self.planted_db = self.folder / "planted.db"
        self.orders = self.folder / "work-orders.jsonl"
        self.decisions = self.folder / "simulated-decisions.jsonl"
        self.head = self.folder / "head.json"

    @property
    def databases(self):
        return ["--db", self.db, "--planted", self.planted_db]

    def system(self) -> WorkOrderSystem:
        return WorkOrderSystem(self.orders, config().reserved_target_prefix)

    def set_up(self) -> None:
        """Create the databases, then import and approve the planted errors, with ``rp``."""
        self.folder.mkdir(parents=True, exist_ok=False)
        rp("init", *self.databases)
        settings = ["--config", SETTINGS, "--planted", self.planted_db]
        rp("plant", "import", *settings, *PLANTED)
        for path in PLANTED:
            rp(
                "plant",
                "approve",
                *settings,
                "--approver",
                APPROVER,
                load_file(path)["planted_error_id"],
            )

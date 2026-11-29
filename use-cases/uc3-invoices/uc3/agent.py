"""The agent: the OpenAI Agents SDK with a script in place of a model.

It is given one proposed payment decision, calls ``post_payment`` with it, and the SDK pauses
the run. ReviewProof's ``ReviewTools`` builds that tool; the agent never gets the write
function.

Two things are kept in the agent's own file: each run's newest saved state, and **everything
the scripted model was given,** which is what a real model's provider would receive.
"""

import json
import random
import sqlite3
from collections.abc import Callable
from contextlib import closing
from pathlib import Path

from agents import Agent, Runner, RunState
from agents.items import ModelResponse
from agents.models.interface import Model
from agents.usage import Usage
from openai.types.responses import (
    ResponseFunctionToolCall,
    ResponseOutputMessage,
    ResponseOutputText,
)
from reviewproof import Oversight
from reviewproof.adapters.openai_agents import ReviewTools
from reviewproof.adapters.tool import ReviewedTool

from uc3 import app
from uc3.desk import Desk

TOOL = "post_payment"
#: The tool's argument that names the record to write. It is never part of the item.
TARGET = "record_id"
_SCHEMA = """
CREATE TABLE IF NOT EXISTS states (run_id TEXT PRIMARY KEY, state TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS model_inputs (run_id TEXT NOT NULL, given TEXT NOT NULL);
"""


class Store:
    """The agent's own saved state."""

    def __init__(self, path: Path):
        self.path = Path(path)
        with closing(sqlite3.connect(self.path)) as db:
            db.executescript(_SCHEMA)

    def query(self, sql: str, arguments=()) -> list[tuple]:
        with closing(sqlite3.connect(self.path)) as db, db:
            return db.execute(sql, arguments).fetchall()

    def save(self, run_id: str, state: dict) -> None:
        self.query(
            "INSERT INTO states VALUES (?, ?) ON CONFLICT(run_id) DO UPDATE SET state = ?",
            (run_id, json.dumps(state), json.dumps(state)),
        )

    def load(self, run_id: str) -> dict:
        [(state,)] = self.query("SELECT state FROM states WHERE run_id = ?", (run_id,))
        return json.loads(state)

    def tool_replies(self, run_id: str) -> list[str]:
        """What the model was given as the tool's result."""
        found = []
        for (given,) in self.query("SELECT given FROM model_inputs WHERE run_id = ?", (run_id,)):
            found += [
                entry["output"]
                for entry in json.loads(given)
                if isinstance(entry, dict) and entry.get("type") == "function_call_output"
            ]
        return found


def start_message(record_id: str, proposal: dict) -> str:
    """What the run starts from: the call the scripted model will make."""
    return json.dumps({**proposal, TARGET: record_id})


class ScriptedModel(Model):
    """Not an AI. Asks for one call with the arguments it was given, then answers "done"."""

    def __init__(self, store: Store, run_id: str):
        self._store = store
        self._run_id = run_id

    async def get_response(self, *arguments, **keywords):
        history = arguments[1] if len(arguments) > 1 else keywords["input"]
        history = [{"role": "user", "content": history}] if isinstance(history, str) else history
        self._store.query(
            "INSERT INTO model_inputs VALUES (?, ?)",
            (self._run_id, json.dumps(history, default=str)),
        )
        if any(entry.get("type") == "function_call_output" for entry in history):
            text = ResponseOutputText(type="output_text", text="Done.", annotations=[])
            output = [
                ResponseOutputMessage(
                    id="message",
                    type="message",
                    role="assistant",
                    status="completed",
                    content=[text],
                )
            ]
        else:
            output = [
                ResponseFunctionToolCall(
                    type="function_call",
                    call_id="call-1",
                    name=TOOL,
                    arguments=history[0]["content"],
                )
            ]
        return ModelResponse(output=output, usage=Usage(), response_id=None)

    def stream_response(self, *arguments, **keywords):
        raise NotImplementedError("UC3 does not stream")


def arguments_schema(settings) -> dict:
    """The tool takes the item's fields, and the record to write."""
    path = settings.queues[app.QUEUE].item_schema
    item = json.loads(Path(path).read_text(encoding="utf-8"))
    item.pop("$schema", None)
    return {
        **item,
        "properties": {**item["properties"], TARGET: {"type": "string"}},
        "required": [*item["required"], TARGET],
    }


class InvoiceAgent:
    """The reviewed tool, the SDK adapter, and the three things a program does with a run."""

    def __init__(
        self,
        run: app.Run,
        desk: Desk,
        clock: Callable[[], str],
        rng: random.Random,
        write: Callable[..., str] | None = None,
        config=None,
    ):
        self.settings = config or app.config()
        self.desk = desk
        self.store = Store(run.agent_state)
        self.tool = ReviewedTool(
            # A new one each time: an instance belongs to one thread.
            lambda: Oversight(
                self.settings, app.QUEUE, run.db, run.planted_db, rng=rng, clock=clock
            ),
            write or run.finance_system().post_payment,
            target_argument=TARGET,
            enqueue_for=desk.enqueue_for,
            reviewer=desk.reviewer_for,
            approved_payload=desk.edit_for,
        )
        self.review = ReviewTools({TOOL: self.tool}, run_id=lambda context: context["run_id"])

    def build(self, run_id: str) -> Agent:
        return Agent(
            name="invoice-assistant",
            model=ScriptedModel(self.store, run_id),
            tools=[
                self.review.function_tool(
                    TOOL,
                    description="Post a payment decision for a carrier's invoice.",
                    params_json_schema=arguments_schema(self.settings),
                    strict_json_schema=False,
                )
            ],
        )

    async def start(self, run_id: str, record_id: str, proposal: dict) -> None:
        """Run until the call pauses, send it to review, and save the state."""
        result = await Runner.run(
            self.build(run_id),
            start_message(record_id, proposal),
            context={"run_id": run_id},
        )
        if not result.interruptions:
            raise RuntimeError(f"the run {run_id} did not pause for review")
        self.review.submit(result)
        self.store.save(run_id, result.to_state().to_json())

    async def resume(self, run_id: str) -> str:
        """Carry on from the **newest** saved state, if the call has been decided. Returns
        ``"waiting"`` or ``"finished"``. Errors reach the caller, which must not retry a failed
        write without a person checking the finance system.
        """
        agent = self.build(run_id)
        state = await RunState.from_json(agent, self.store.load(run_id))
        if not self.review.apply_decisions(state, run_id):
            return "waiting"
        result = await Runner.run(agent, state)
        if result.interruptions:
            raise RuntimeError(f"the run {run_id} paused again")
        self.store.save(run_id, result.to_state().to_json())
        return "finished"

"""The agent: Pydantic AI with a script in place of a model.

It is given one proposed kitchen order, calls ``send_kitchen_order`` with it, and the run
pauses. ReviewProof's ``ReviewTools`` builds that tool; the agent never gets the write
function.

Two things are kept in the agent's own file: each run's newest messages and pause, and
**everything the scripted model was given,** which is what a real model's provider would
receive.
"""

import json
import os
import random
import sqlite3
from collections.abc import Callable
from contextlib import closing
from pathlib import Path

from pydantic import TypeAdapter
from pydantic_ai import Agent, DeferredToolRequests
from pydantic_ai.messages import (
    ModelMessagesTypeAdapter,
    ModelResponse,
    TextPart,
    ToolCallPart,
    ToolReturnPart,
    UserPromptPart,
)
from pydantic_ai.models.function import FunctionModel
from reviewproof.adapters.pydantic_ai import ReviewTools
from reviewproof.adapters.tool import ReviewedTool

from uc4 import app
from uc4.desk import Desk

os.environ.setdefault("PYDANTIC_AI_NO_BANNER", "1")

TOOL = "send_kitchen_order"
#: The tool's argument that names the record to write. It is never part of the item.
TARGET = "record_id"
PAUSE = TypeAdapter(DeferredToolRequests)
_SCHEMA = """
CREATE TABLE IF NOT EXISTS states (
    run_id TEXT PRIMARY KEY, messages TEXT NOT NULL, pause TEXT);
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

    def save(self, run_id: str, messages: bytes, pause: bytes | None) -> None:
        """Only the newest messages and pause are kept: resuming an older pause would run
        finished calls again.
        """
        values = (messages.decode(), None if pause is None else pause.decode())
        self.query(
            "INSERT INTO states VALUES (?, ?, ?) "
            "ON CONFLICT(run_id) DO UPDATE SET messages = ?, pause = ?",
            (run_id, *values, *values),
        )

    def load(self, run_id: str) -> tuple[str, str | None]:
        [row] = self.query("SELECT messages, pause FROM states WHERE run_id = ?", (run_id,))
        return row

    def tool_replies(self, run_id: str) -> list[str]:
        """What the model was given as the tool's result."""
        found = []
        for (given,) in self.query("SELECT given FROM model_inputs WHERE run_id = ?", (run_id,)):
            for message in ModelMessagesTypeAdapter.validate_json(given):
                found += [
                    part.model_response_str()
                    for part in message.parts
                    if isinstance(part, ToolReturnPart)
                ]
        return found


def scripted(store: Store, run_id: str) -> FunctionModel:
    """Not an AI. Asks for one call with the arguments it was given, then answers "Done."."""

    def respond(messages, info):
        store.query(
            "INSERT INTO model_inputs VALUES (?, ?)",
            (run_id, ModelMessagesTypeAdapter.dump_json(messages).decode()),
        )
        if any(isinstance(p, ToolReturnPart) for m in messages for p in m.parts):
            return ModelResponse(parts=[TextPart("Done.")])
        [prompt] = [p for p in messages[0].parts if isinstance(p, UserPromptPart)]
        return ModelResponse(
            parts=[ToolCallPart(TOOL, json.loads(prompt.content), tool_call_id="call-1")]
        )

    return FunctionModel(respond)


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


class KitchenAgent:
    """The reviewed tool, the adapter, and the two things a program does with a run."""

    def __init__(
        self,
        run: app.Run,
        desk: Desk,
        clock: Callable[[], str],
        rng: random.Random,
        write: Callable[..., str] | None = None,
        planted_rate: float | None = None,
    ):
        self.run = run
        self.desk = desk
        self.store = Store(run.agent_state)
        self.tool = ReviewedTool(
            # A new one each time: an instance belongs to one thread.
            lambda: run.open_oversight(clock=clock, rng=rng, planted_rate=planted_rate),
            write or run.kitchen_system().send_order,
            target_argument=TARGET,
            enqueue_for=desk.enqueue_for,
            reviewer=desk.reviewer_for,
            approved_payload=desk.edit_for,
        )
        self.review = ReviewTools({TOOL: self.tool}, run_id=lambda deps: deps["run_id"])

    def build(self, run_id: str) -> Agent:
        return Agent(
            scripted(self.store, run_id),
            tools=[
                self.review.tool(
                    TOOL,
                    description="Send a kitchen order for a booking.",
                    parameters_json_schema=arguments_schema(self.run.config()),
                )
            ],
            output_type=[str, DeferredToolRequests],
        )

    async def start(self, run_id: str, record_id: str, proposal: dict) -> None:
        """Run until the call pauses, send it to review, and save the state."""
        result = await self.build(run_id).run(
            json.dumps({**proposal, TARGET: record_id}), deps={"run_id": run_id}
        )
        if not isinstance(result.output, DeferredToolRequests):
            raise RuntimeError(f"the run {run_id} did not pause for review")
        self.review.submit(result.output, run_id)
        self.store.save(run_id, result.all_messages_json(), PAUSE.dump_json(result.output))

    async def resume(self, run_id: str) -> str:
        """Carry on from the **newest** saved state, if the call has been decided. Returns
        ``"waiting"`` or ``"finished"``. A failed tool raises ``RunStopped``, which is not an
        ``Exception``: the caller must catch it by name.
        """
        messages, pause = self.store.load(run_id)
        if pause is None:
            return "finished"
        requests = PAUSE.validate_json(pause)
        answers = self.review.decisions(requests, run_id)
        if answers is None:
            return "waiting"
        result = await self.build(run_id).run(
            message_history=ModelMessagesTypeAdapter.validate_json(messages),
            deferred_tool_results=answers,
            deps={"run_id": run_id},
        )
        if isinstance(result.output, DeferredToolRequests):
            raise RuntimeError(f"the run {run_id} paused again")
        self.store.save(run_id, result.all_messages_json(), None)
        return "finished"

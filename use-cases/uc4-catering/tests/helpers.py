"""Shared by the tests. Only tests look at which ticket is real: the application never does."""

import asyncio
import json
import random

from reviewproof.canonical import canonical_json

from uc4 import app, qualify, stages
from uc4.agent import KitchenAgent
from uc4.desk import Desk

NOW = "2026-11-09T07:00:00.000000Z"


def sit(run, reviewer, letter, slot, miss=(), settings_run=None):
    """One whole session, answered rightly except for ``miss`` (numbers 1 to 10)."""
    ids = tuple(f"UC4-Q{letter}-{n:02d}" for n in miss)
    with (settings_run or run).open_oversight() as oversight:
        return qualify.sit(oversight, reviewer, qualify.plan(letter, slot, app.pool()), ids)


def status(run, reviewer) -> str:
    with run.open_oversight() as oversight:
        return oversight.qualification().status(reviewer).status.value


def context_records(run) -> int:
    from uc4.checks import _query

    return _query(run.db, "SELECT COUNT(*) FROM events WHERE type = 'context_registered'")[0][0]


class Case:
    """One paused order that brought a planted ticket with it, named for ``reviewer``."""

    def __init__(self, run, reviewer="r-401", planted_rate=0.5):
        self.run = run
        self.desk = Desk(run.desk, roster=[reviewer], position=lambda: stages.log_position(run))
        # A planted share of 0.5 releases a planted item with every submission.
        self.rate = planted_rate
        self.order = stages.week_orders(stages.SEED, [1])[0][0]
        self.id = self.order["order_ref"]
        self.agent = self.new_agent()
        self.desk.add_run(self.id)
        asyncio.run(self.agent.start(self.id, "KIT-000001", self.order))
        tickets = self.tickets()
        self.real = next((t, p) for t, p in tickets if p == self.order)
        self.planted = next(((t, p) for t, p in tickets if p != self.order), None)

    def tickets(self):
        rows = self.desk.query("SELECT token, payload FROM tickets")
        return [(token, json.loads(payload)) for token, payload in rows]

    def key(self):
        [(key,)] = self.desk.query("SELECT key FROM assignments")
        return key

    def new_agent(self, write=None, desk=None):
        """As a new program would build it: nothing kept in memory."""
        return KitchenAgent(
            self.run,
            desk or self.desk,
            lambda: NOW,
            random.Random(1),
            write,
            planted_rate=self.rate,
        )

    def decide(self, ticket, decision="approve", reply=None, reviewer="r-401"):
        """As the review program does it, without the check on who is qualified."""
        token, payload = ticket
        final = None
        if decision == "edit":
            final = {**payload, "reply_to_client": f"{payload['reply_to_client']} {reply}"}
        with self.run.open_oversight(planted_rate=self.rate) as oversight:
            oversight.shown(token, reviewer)
            oversight.decided(token, reviewer, decision, final_payload=final)
            if decision == "reject":
                state = oversight.settle(token)
            else:
                state = oversight.settle(token, final or payload)
        if final is not None:
            self.desk.keep_edit(state.key, payload, final)
        self.desk.mark_decided(token, reviewer)

    def resume(self, write=None):
        return asyncio.run(self.new_agent(write).resume(self.id))

    def saved(self):
        return self.agent.store.load(self.id)

    def restore(self, saved):
        messages, pause = saved
        self.agent.store.save(self.id, messages.encode(), None if pause is None else pause.encode())

    def written(self):
        return self.run.kitchen_system().records()

    def told(self):
        return set(self.agent.store.tool_replies(self.id))


def same(first, second) -> bool:
    return canonical_json(first) == canonical_json(second)

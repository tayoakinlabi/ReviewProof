"""The shared part of the agent-library adapters, run against a stand-in library.

The stand-in behaves as badly as the real ones were observed to (ADR-005): a paused step runs
again from its start, a saved pause can be resumed any number of times, resuming is believed
without question, and the tool can be run with no pause.
"""

import contextlib
import copy
import dataclasses
import json
import re
import textwrap
from pathlib import Path

import pytest
from conformance import PROPOSAL, AdapterConformance, Harness, World

from reviewproof import CallState, GuardError, OversightError, Ticket
from reviewproof.adapters.tool import NOT_APPROVED, ReviewedTool, ReviewPending
from reviewproof.metrics.projection import load
from reviewproof.report import build


class _Pause(Exception):
    pass


class StandInHarness(Harness):
    """Each call has its own step, which runs from the top on every resume."""

    key = "thread-1/call-0"

    def __init__(self, tool, *proposals):
        super().__init__(tool, *proposals)
        calls = [
            {"key": f"thread-1/call-{n}", "arguments": arguments, "approved": False, "done": False}
            for n, arguments in enumerate(proposals)
        ]
        self.state = {"calls": calls, "replies": []}
        self.asked = 0

    def _ask_model(self):
        self.asked += 1

    def _step(self, call):
        self.tool.submit(call["key"], call["arguments"])
        if not call["approved"]:
            raise _Pause("A review is pending.")
        outcome = self.tool.run(call["key"], call["arguments"])
        self.state["replies"].append(json.dumps(outcome.reply))
        call["done"] = True

    def _run(self):
        """Run every unfinished step. The model is asked again once all have finished."""
        for call in [c for c in self.state["calls"] if not c["done"]]:
            with contextlib.suppress(_Pause):
                self._step(call)
        if all(c["done"] for c in self.state["calls"]):
            self._ask_model()

    def start(self):
        self._ask_model()
        self._run()

    def saved_state(self):
        return json.dumps(self.state) + "A review is pending."

    def resume(self):
        for call in self.state["calls"]:
            if self.tool.state(call["key"]) is not CallState.WAITING:
                call["approved"] = True
        self._run()

    def force_resume(self):
        for call in self.state["calls"]:
            call["approved"] = True
        self._run()

    def run_without_pause(self):
        self.tool.run(self.key, self.arguments)

    def snapshot(self):
        return copy.deepcopy(self.state)

    def restore(self, snapshot):
        self.state = copy.deepcopy(snapshot)

    def replies(self):
        return list(self.state["replies"])

    def model_calls(self):
        return self.asked


class TestStandInAdapter(AdapterConformance):
    harness = StandInHarness


# ----------------------------------------------------------------- the shared part alone


@pytest.fixture
def world(make, offline):
    return World(make, StandInHarness)


def approved(world):
    world.tool.submit("k", PROPOSAL)
    real, _ = world.tickets()
    world.decide(real)
    return real


@pytest.mark.parametrize(
    "change",
    [
        {"record_id": "QMS-REC-0002"},
        {"classification_rationale": "something nobody reviewed"},
        {"extra_argument": 1},
    ],
)
def test_arguments_changed_on_resume_write_nothing(world, change):
    approved(world)
    events = world.events()
    with pytest.raises(OversightError, match="already used"):
        world.tool.run("k", {**PROPOSAL, **change})
    assert world.written == []
    assert world.events() == events
    assert world.tool.run("k", PROPOSAL).executed


def test_submit_and_run_return_no_ticket(world):
    assert world.tool.submit("k", PROPOSAL) is None
    real, planted = world.tickets()
    world.decide(real)
    outcome = world.tool.run("k", PROPOSAL)
    assert (outcome.executed, outcome.reply, outcome.edited_fields) == (True, "record saved", ())
    assert "record saved" not in repr(outcome)
    assert real not in str(outcome) and planted not in str(outcome)


def test_a_rejection_is_a_reply_and_may_be_asked_for_again(world):
    world.tool.submit("k", PROPOSAL)
    real, _ = world.tickets()
    world.decide(real, "reject")
    for _ in range(2):
        outcome = world.tool.run("k", PROPOSAL)
        assert (outcome.executed, outcome.reply) == (False, NOT_APPROVED)
    assert world.written == []


def test_every_submit_hands_over_every_ticket_so_a_crash_loses_nothing(world):
    handed = []
    deployment = world.deployment
    fail = [True]

    def enqueue(ticket):
        handed.append(ticket.token)
        if fail[0]:
            raise ConnectionError("the queue is down")

    tool = ReviewedTool(world.tool._open, world.write, target_argument="record_id", enqueue=enqueue)
    with pytest.raises(ConnectionError):
        tool.submit("k", PROPOSAL)
    fail[0] = False
    tool.submit("k", PROPOSAL)
    assert len(set(handed)) == 2 and handed[1:].count(handed[0]) == 1
    assert deployment.verify().ok


def test_the_reviewer_is_passed_on_and_must_not_change(world):
    names = iter(["r-1", "r-1", "r-2"])
    tool = world.make_tool(reviewer=lambda key: next(names))
    tool.submit("k", PROPOSAL)
    rows = world.deployment.query("SELECT DISTINCT reviewer FROM submission_keys", planted=True)
    assert [r["reviewer"] for r in rows] == ["r-1"]
    tool.submit("k", PROPOSAL)
    with pytest.raises(OversightError, match="already used"):
        tool.submit("k", PROPOSAL)


@pytest.mark.parametrize(
    ("final", "message"),
    [
        ({"record_id": "QMS-REC-0009"}, "cannot change what is written to"),
        ("not a mapping", "must be a mapping"),
    ],
)
def test_a_bad_edit_writes_nothing(world, final, message):
    world.tool.submit("k", PROPOSAL)
    real, _ = world.tickets()
    world.decide(real, "edit", {**world.queue[real], "classification_rationale": "x"})
    world.edits["k"] = final
    with pytest.raises(OversightError, match=message):
        world.tool.run("k", PROPOSAL)
    assert world.written == []


def test_an_edit_other_than_the_recorded_one_writes_nothing(world):
    world.tool.submit("k", PROPOSAL)
    real, _ = world.tickets()
    recorded = {**world.queue[real], "classification_rationale": "x"}
    world.decide(real, "edit", recorded)
    world.edits["k"] = {**recorded, "classification_rationale": "y"}
    with pytest.raises(GuardError):
        world.tool.run("k", PROPOSAL)
    world.edits["k"] = recorded
    assert world.tool.run("k", PROPOSAL).edited_fields == ("classification_rationale",)


def test_running_before_a_decision(world):
    world.tool.submit("k", PROPOSAL)
    with pytest.raises(ReviewPending, match="Nothing was executed"):
        world.tool.run("k", PROPOSAL)


@pytest.mark.parametrize(
    "arguments",
    [None, {}, {"record_id": 7}, {"record_id": ""}, {"record_id": "QMS-1", "x": object()}],
)
def test_arguments_that_cannot_be_reviewed(world, arguments):
    events = world.events()
    with pytest.raises(OversightError):
        world.tool.submit("k", arguments)
    assert world.events() == events and world.queue == {}


async def _asynchronous(**arguments):
    return None


class _AsynchronousObject:
    async def __call__(self, **arguments):
        return None


@pytest.mark.parametrize("write", [_asynchronous, _AsynchronousObject()])
def test_an_asynchronous_write_is_refused(world, write):
    with pytest.raises(OversightError, match="synchronous"):
        ReviewedTool(world.tool._open, write, target_argument="record_id", enqueue=print)


def test_a_write_that_returns_something_to_await_counts_as_failed(world):
    tool = ReviewedTool(
        world.tool._open,
        lambda **arguments: _asynchronous(),
        target_argument="record_id",
        enqueue=lambda ticket: world.queue.setdefault(ticket.token, ticket.payload),
    )
    tool.submit("k", PROPOSAL)
    real, _ = world.tickets()
    world.decide(real)
    with pytest.raises(TypeError, match="may not have run"):
        tool.run("k", PROPOSAL)
    types = [r["type"] for r in world.deployment.query("SELECT type FROM events")]
    assert "execute_failed" in types and "executed" not in types


@pytest.mark.parametrize("broken", ["open_oversight", "write", "enqueue", "target_argument"])
def test_bad_settings(world, broken):
    settings = {
        "open_oversight": world.tool._open,
        "write": world.write,
        "target_argument": "record_id",
        "enqueue": print,
    }
    settings[broken] = None
    with pytest.raises(OversightError, match=broken):
        ReviewedTool(settings.pop("open_oversight"), settings.pop("write"), **settings)


# ----------------------------------------------------------------- enqueue_for (ADR-011)


def tool_with(world, **hand_over):
    return ReviewedTool(world.tool._open, world.write, target_argument="record_id", **hand_over)


@pytest.mark.req("REQ-065")
def test_enqueue_for_is_told_the_submissions_reviewer_with_each_ticket(world):
    handed, asked = [], []

    def reviewer(key):
        asked.append(key)
        return "r-7"

    tool = tool_with(world, enqueue_for=lambda t, who: handed.append((t, who)), reviewer=reviewer)
    tool.submit("k", PROPOSAL)
    assert len(handed) == 2 and {who for _, who in handed} == {"r-7"}
    assert len(asked) == 1  # once for each submission, not once for each ticket
    first = sorted(t.token for t, _ in handed)
    handed.clear()
    tool.submit("k", PROPOSAL)  # a repeat hands over every ticket again
    assert sorted(t.token for t, _ in handed) == first and len(asked) == 2
    assert {who for _, who in handed} == {"r-7"}
    # The reviewer and the key go to the application alone.
    assert [f.name for f in dataclasses.fields(Ticket)] == ["token", "payload"]
    for ticket, _ in handed:
        assert "r-7" not in json.dumps(dict(ticket.payload))


@pytest.mark.req("REQ-065")
def test_without_a_reviewer_function_enqueue_for_is_told_none(world):
    handed = []
    tool_with(world, enqueue_for=lambda t, who: handed.append(who)).submit("k", PROPOSAL)
    assert handed == [None, None]


def test_enqueue_still_gets_the_ticket_alone(world):
    handed = []
    tool = tool_with(world, enqueue=handed.append, reviewer=lambda key: "r-7")
    tool.submit("k", PROPOSAL)
    assert len(handed) == 2 and all(isinstance(t, Ticket) for t in handed)


@pytest.mark.parametrize(
    ("hand_over", "message"),
    [
        ({}, "exactly one of enqueue and enqueue_for"),
        ({"enqueue": print, "enqueue_for": print}, "exactly one of enqueue and enqueue_for"),
        ({"enqueue_for": "queue"}, "enqueue_for must be a function"),
        ({"enqueue": "queue"}, "enqueue must be a function"),
    ],
    ids=["neither", "both", "bad enqueue_for", "bad enqueue"],
)
def test_exactly_one_way_of_handing_over_is_accepted(world, hand_over, message):
    with pytest.raises(OversightError, match=message):
        tool_with(world, **hand_over)


# ----------------------------------------------------------------- passing tickets on (ADR-014)


def desk_tool(world, handed, **options):
    """A tool whose application keeps who holds each ticket, and no key or grouping."""

    def enqueue_for(ticket, reviewer):
        world.queue.setdefault(ticket.token, ticket.payload)
        handed.append((ticket.token, reviewer))

    return tool_with(world, enqueue_for=enqueue_for, reviewer=lambda key: "r-named", **options)


@pytest.mark.req("REQ-066")
@pytest.mark.parametrize("first", ["real", "planted"])
@pytest.mark.parametrize("decision", ["approve", "edit"])
@pytest.mark.parametrize("moved", [("real",), ("planted",), ("real", "planted")], ids="-".join)
def test_a_pair_moved_apart_still_runs_the_real_action_once(world, moved, decision, first):
    handed, edits = [], []

    def approved_payload(key, proposal):
        return next(edited for shown, edited in edits if shown == proposal)

    tool = desk_tool(world, handed, approved_payload=approved_payload)
    tool.submit("k", PROPOSAL)
    tokens = dict(zip(("real", "planted"), world.tickets(), strict=True))
    holder = dict(handed)
    for which in moved:
        holder[tokens[which]] = f"r-for-the-{which}-one"
    for which in (first, "planted" if first == "real" else "real"):
        token = tokens[which]
        shown, who = dict(world.queue[token]), holder[token]
        final = {**shown, "root_cause": f"Checked by {who}"} if decision == "edit" else None
        world.reviews.shown(token, who)
        world.reviews.decided(token, who, decision, final_payload=final)
        world.reviews.settle(token, final or shown)
        if final:
            edits.append((shown, final))
        if which == first == "planted":  # the real one still waits, whoever holds it
            assert tool.state("k") is CallState.WAITING
    tool.submit("k", PROPOSAL)  # as a resumed agent does
    assert len({token for token, _ in handed}) == 2
    assert tool.run("k", PROPOSAL).executed
    [written] = world.written
    assert written["record_id"] == PROPOSAL["record_id"]
    if decision == "edit":
        assert written["root_cause"] == f"Checked by {holder[tokens['real']]}"
    else:
        assert written == PROPOSAL
    assert world.deployment.verify().ok
    deployment = world.deployment
    projection = load(deployment.db, deployment.planted_db)
    report = build(projection, deployment.config, deployment.planted_db)
    assert report.queues[0].routing.elsewhere == (1 if "planted" in moved else 0)


@pytest.mark.req("REQ-047", "REQ-065")
def test_a_repeat_would_take_back_a_passed_on_ticket_unless_it_is_ignored(world):
    handed = []
    tool = desk_tool(world, handed)
    tool.submit("k", PROPOSAL)
    tokens = sorted(token for token, _ in handed)
    ignores = dict(handed)  # keeps who holds a ticket it already has
    stores = dict(handed)  # stores the name it is given, every time
    for held in (ignores, stores):
        held.update(dict.fromkeys(tokens, "r-second"))  # passed on, still waiting
    handed.clear()
    events = world.events()
    tool.submit("k", PROPOSAL)
    assert sorted(handed) == [(token, "r-named") for token in tokens]
    assert world.events() == events
    for token, who in handed:
        ignores.setdefault(token, who)
        stores[token] = who
    assert set(ignores.values()) == {"r-second"}
    assert set(stores.values()) == {"r-named"}


# ----------------------------------------------------------------- keeping edits (ADR-011)

GUIDE = Path(__file__).parents[1] / "docs" / "guides" / "integration.md"


def the_guides_code_for_edits():
    text = GUIDE.read_text(encoding="utf-8")
    blocks = re.findall(r"^ +```python\n(.*?)^ +```$", text, flags=re.MULTILINE | re.DOTALL)
    [code] = [textwrap.dedent(b) for b in blocks if "def approved_payload" in b]
    return code


def edit_both(world, namespace, order):
    """Edit the real and the planted ticket in ``order``, running the guide's code for each:
    all of it the first time, then only what it says to run after every edit.
    """
    code = the_guides_code_for_edits()
    after_every_edit = code.split("# After every edit")[1].split("def approved_payload")[0]
    real, planted = world.tickets()
    tokens = {"real": real, "planted": planted}
    for number, which in enumerate(order):
        token = tokens[which]
        shown = world.queue[token]
        edited = {**shown, "root_cause": f"Corrected on the {which} ticket"}
        world.reviews.shown(token, "r-1")
        world.reviews.decided(token, "r-1", "edit", final_payload=edited)
        namespace.update(oversight=world.reviews, token=token, ticket_payload=shown, edited=edited)
        part = code if number == 0 else "#" + after_every_edit
        exec(compile(part, str(GUIDE), "exec"), namespace)  # noqa: S102


@pytest.mark.parametrize("order", [("real", "planted"), ("planted", "real")], ids="-".join)
def test_the_guides_code_for_edits_gives_the_agent_the_real_edit(world, order):
    namespace = {}
    world.tool = world.make_tool(
        approved_payload=lambda key, proposal: namespace["approved_payload"](key, proposal)
    )
    world.tool.submit("k", PROPOSAL)
    edit_both(world, namespace, order)
    outcome = world.tool.run("k", PROPOSAL)
    assert outcome.executed and outcome.edited_fields == ("root_cause",)
    [written] = world.written
    assert written["root_cause"] == "Corrected on the real ticket"
    assert len(namespace["edits"]) == 1 and len(namespace["edits"]["k"]) == 2


def test_keeping_the_latest_edit_per_key_fails_with_nothing_executed(world):
    """What the guide warns against."""
    namespace = {}
    world.tool = world.make_tool(
        approved_payload=lambda key, proposal: namespace["edits"][key][-1][1]
    )
    world.tool.submit("k", PROPOSAL)
    edit_both(world, namespace, ("real", "planted"))
    with pytest.raises(GuardError, match="not the one that was approved"):
        world.tool.run("k", PROPOSAL)
    assert world.written == []

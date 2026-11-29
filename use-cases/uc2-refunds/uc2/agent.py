"""The agent: a LangGraph graph whose stand-in "model" is a script, not an AI.

It is given one proposed refund, calls ``issue_refund`` with it, and ReviewProof's
``ReviewStep`` takes the call through review. The agent never gets the write function.
"""

import json
import random
from collections.abc import Callable
from typing import Annotated, TypedDict

from langchain_core.messages import AIMessage, AnyMessage, ToolMessage
from langgraph.graph import END, START, StateGraph
from langgraph.graph.message import add_messages
from reviewproof import Oversight
from reviewproof.adapters.langgraph import ReviewStep
from reviewproof.adapters.tool import ReviewedTool

from uc2 import app
from uc2.desk import Desk

TOOL = "issue_refund"


class State(TypedDict):
    messages: Annotated[list[AnyMessage], add_messages]


def thread_config(thread: str) -> dict:
    return {"configurable": {"thread_id": thread}}


def start_message(refund_id: str, proposal: dict) -> dict:
    """What the run starts from: the proposal the scripted model will make."""
    return {"messages": [("user", json.dumps({**proposal, "refund_id": refund_id}))]}


def _scripted_model(state: State) -> dict:
    if isinstance(state["messages"][-1], ToolMessage):
        return {"messages": [AIMessage(content="Done.")]}
    arguments = json.loads(state["messages"][0].content)
    call = {"name": TOOL, "args": arguments, "id": "call-1"}
    return {"messages": [AIMessage(content="", tool_calls=[call])]}


def make_step(
    run: app.Run,
    desk: Desk,
    clock: Callable[[], str],
    rng: random.Random,
    write: Callable[..., str] | None = None,
    config=None,
) -> ReviewStep:
    settings = config or app.config()
    tool = ReviewedTool(
        # A new one each time: an instance belongs to one thread.
        lambda: Oversight(settings, app.QUEUE, run.db, run.planted_db, rng=rng, clock=clock),
        write or run.payment_system().issue_refund,
        target_argument="refund_id",
        enqueue_for=desk.enqueue_for,
        reviewer=desk.reviewer_for,
        approved_payload=desk.edit_for,
    )
    return ReviewStep({TOOL: tool})


def build(checkpointer, step: ReviewStep):
    def route(state: State):
        return step.sends("review", state["messages"][-1].tool_calls) or END

    builder = StateGraph(State)
    builder.add_node("model", _scripted_model)
    builder.add_node("review", step)  # no retry policy
    builder.add_edge(START, "model")
    builder.add_conditional_edges("model", route, ["review", END])
    builder.add_edge("review", "model")
    return builder.compile(checkpointer=checkpointer)

# ADR-011: Changes from the second use case

- **Status:** Accepted
- **Date:** 2026-11-28

## Context

Building a use case with release 0.2.0 and LangGraph 1.2.24 from PyPI, with made-up data and
simulated reviewers, showed three problems. **It was not used with real reviewers or on a real
queue.** All three are in parts that every agent library adapter relies on, or in a guide.

1. **Edits.** A real and a planted ticket share one key. [`ReviewedTool`](../../src/reviewproof/adapters/tool.py)
   asks the application for the edited version of the real action with
   `approved_payload(key, proposal)`, and the application must not know which ticket is real.
   The [integration guide](../guides/integration.md#agents-that-pause-and-resume) does not say
   how to find the right edit. In a test that edited both tickets, the planted one last, **keeping
   the latest edit for each key** made the resumed run fail: nothing was executed, and the
   approved action was lost. That happens when a reviewer catches the planted error after
   editing the real item. Keeping each edit with the content of the ticket it was made to, and
   returning the one whose content equals `proposal`, made the real edit.
2. **Routing.** When the application names a reviewer, every ticket must go to that person.
   `ReviewedTool` calls `enqueue(ticket)` without saying who that is, so the application has to
   remember what its own `reviewer(key)` function returned just before. The plain
   [`gate`](../../src/reviewproof/adapters/plain.py) helper has the same gap.
3. **Failed resumes.** The [LangGraph guide](../guides/langgraph.md#rules) says of
   `resume_command()` that "a resumed pause is not offered again". **A pause whose resume failed
   is offered again.** Tested on 28 November 2026:

   | What failed | Offered again | Resuming again |
   | --- | --- | --- |
   | The write function | Yes | Raised "execution has already been requested for this item". The function was not called again |
   | Before it was reached: the database could not be opened | Yes | Carried out the action, once |
   | Before it was reached: the edit could not be fetched | Yes | Carried out the edit, once |

No problem here let anything unapproved be done, or anything be done twice.

## Decision

Fix the two guides, and let an application be told the reviewer with each ticket. No database
change, and no change to what the gate, guard or log do. Release with 0.3.0.

### 1. Say how to keep edits

**Integration guide,** under agents that pause, the point on edits gains:

> **A real and a planted ticket can share a key, and you cannot know which is which, so never
> keep edits by key alone.** Keep each edit with its key **and the content of the ticket it was
> made to,** and return the one whose ticket content equals `proposal`. If you keep only the
> latest edit for each key, an edit to a planted item can replace the real one: nothing is then
> executed, and the run stops.

with this code, in storage that reviewers cannot read:

```python
edits = {}  # key -> [(the ticket's content, the content as edited)]

# After every edit, the same way for every ticket:
status = oversight.settle(token, edited)
edits.setdefault(status.key, []).append((ticket_payload, edited))


def approved_payload(key, proposal):
    return next(edited for shown, edited in edits[key] if shown == proposal)
```

If a planted item's content equalled the real proposal, this could return the wrong edit. The
guard would then refuse it and nothing would be executed.

### 2. `enqueue_for(ticket, reviewer)`

`ReviewedTool`, `adapters.gate` and `Oversight.gate` take a new optional argument,
`enqueue_for`, **instead of** `enqueue`.

- Give exactly one of the two. Giving both, or neither, is refused.
- `enqueue_for(ticket, reviewer)` is called wherever `enqueue(ticket)` would be: for every
  ticket on every submission, repeats included.
- `reviewer` is the ID that the `reviewer` function returned **for that submission,** the same
  one for both tickets of a pair, or `None` without a `reviewer` function. The function is
  called no more often than now.
- Nothing is added to `Ticket`, which still holds only a token and the content.
- **The key is not passed.** The two tickets of a pair share it, so an application that stored
  it with its queue would be storing which items arrived together, where a review screen could
  use it. `settle()` returns the key after a decision, when it is needed.
- Code that uses `enqueue` is unaffected.

The integration guide shows both. A new requirement, **REQ-065:** where an application asks to be
told, hand over each ticket together with the reviewer named for its submission, and put neither
the reviewer nor the key on the ticket. The risk assessment lists it under the risk that
reviewers can tell which items are planted.

### 3. Correct the LangGraph guide, and keep the behaviour

The rule on resuming becomes:

> **Resume with `resume_command()`.** It offers only pauses whose action has been decided. What
> you pass back on resume is ignored: the recorded decision is what counts. A pause that resumed
> successfully is not offered again. **One whose resume failed is offered again.** Resuming it
> cannot write twice: once ReviewProof has recorded that it is about to call your write
> function, it raises an error and never calls it again. If the failure came before that, for
> example a database that could not be reached, the next resume carries out the action. **Do not
> resume failed runs in a loop:** record each failure, and have a person check the target system
> first.

The code does not change. The OpenAI Agents SDK guide already says not to carry on from a saved
state after a failed write.

## Alternatives not chosen

- **Have `resume_command()` leave out an action whose execution was already requested.** It would
  stop the repeated errors, but the run would then stay paused with nothing saying so. That
  includes a run whose write succeeded just before the program stopped. An error that keeps
  arriving is safer than silence.
- **Let ReviewProof choose the edit:** the application would return every edit kept under a key,
  and ReviewProof would use the one that matches its record of the real decision. **This is
  sturdier than a guide:** keeping edits by key alone would then work, and equal contents would
  not matter. It adds to the interface, passes planted items' edits back into ReviewProof, and
  needs its own checks. Not proposed now. If another use case gets edits wrong despite the
  guide, reconsider it.
- **Put the reviewer or key on `Ticket`.** A ticket is what the review screen is built from. The
  key would show which two tickets are a pair.
- **Pass the reviewer to `enqueue` when its signature accepts a second argument.** Behaviour
  that depends on a function's signature is easy to trigger by accident.
- **Tell applications to remember the reviewer themselves,** per thread. It works only while
  each thread handles one submission at a time, and nothing says when that stops being true.

## Consequences

- **No database change.** `oversight.db` and `planted.db` stay at schema version 4.
- `enqueue` becomes optional in three places, because `enqueue_for` can replace it.
- Release 0.3.0's notes must say that the LangGraph guide was wrong about failed resumes, so
  that anyone who built a scheduler on it checks theirs, and that **no outside quality
  specialist has reviewed these changes and they have not been tested with independent
  reviewers or on a real queue.**

## Checks before accepting an implementation

- `enqueue` behaves as before. Exactly one of the two is accepted, in all three places.
- `enqueue_for` gets the same reviewer for both tickets of a pair and again on a repeat, `None`
  without a reviewer function, and the function is called no more often than before. No ticket
  gains a field.
- The guide's code for edits runs as written. With both tickets of a pair edited, in either
  order, the real edit is made; keeping only the latest edit per key makes the run fail with
  nothing executed.
- With LangGraph, each row of the table above is a test: failed in the write function, offered
  again and not called again; failed before it, offered again and carried out once.
- REQ-065 has tagged tests, and the validation pack's checks and traceability matrix pass.
- Databases made by 0.2.0 open without an upgrade, and their logs verify.
- Breaking each new safeguard makes a test fail.
- A copy of the use case, with a package built from the new code, drops its own workaround for
  routing, uses `enqueue_for`, and passes its checks and tests.

## How the implementation was checked

- Automated tests cover `enqueue_for` in all three places and what is refused. One runs the
  guide's code for edits exactly as written, on real decisions, with both tickets edited in
  either order; another shows that keeping the latest edit per key fails with nothing executed.
  With LangGraph, tests cover each row of the table above.
- On 28 November 2026, databases made by release 0.2.0 from PyPI were verified by the new code
  against a head that 0.2.0 had exported, then used through `ReviewedTool` with `enqueue_for`
  without an upgrade, and verified again.
- The same day, a copy of the use case, with a package built from the new code, replaced its
  routing workaround with `enqueue_for`. It made the same 180 simulated decisions as with
  0.2.0 and the workaround, and passed its checks and tests.
- Breaking each of 10 safeguards in turn, two of them in the guide's code, made a test fail.
  The comparisons were run by hand.
- **Not checked:** whether developers who read the guide keep edits correctly, the guidance
  with any agent library other than LangGraph and the tests' stand-in, and real reviewers.


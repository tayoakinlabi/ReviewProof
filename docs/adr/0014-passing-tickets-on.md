# ADR-014: Passing tickets on without knowing which arrived together

- **Status:** Accepted
- **Date:** 2026-11-29

## Context

[ADR-013](0013-changes-from-the-fourth-use-case.md#5-passing-tickets-on-guidance-only) added
advice on passing a waiting ticket to someone else, now in the integration guide's rule on a
named reviewer. Part of it is to **move together the tickets that arrived together.** No reason
was given.

Running the four use cases on a development build of 0.3.0, the one that passes tickets on
could not follow this through `ReviewedTool` with what it is given. Neither `enqueue(ticket)`
nor `enqueue_for(ticket, reviewer)` says which tickets arrived together. It had to note which
action its `reviewer` function was last asked about, on the same thread, and keep that action's
key beside each ticket.

1. **Nothing found in ReviewProof needs it.** The rules about tickets that arrive together are
   to hide that from reviewers, and, **when they are submitted,** to send them to the named
   person. The planted item was chosen as one that person had not met. Once a ticket moves,
   that no longer holds for it, whoever has the other. Reviewing, settling, executing and
   resuming each act on one item or on the key's real item, and the report's routing figure
   counts planted items one by one. The log does not record which items arrived together, so no
   score can depend on it.

   This was tried on invented data, through `ReviewedTool` with `enqueue_for`. Of a pair,
   the real ticket, the planted one, or both (to two different people) were moved. Both were
   then approved, or both edited, in either order. In all 12 cases the real action ran once,
   with the edit made to the real item where there was one, a repeated submission added no
   ticket, the log verified, and the report counted the planted item if it had moved.
2. **Moving a pair apart should show a reviewer nothing new.** This is reasoning, not a
   trial. Reviewers must not see which tickets arrived together, so two of them cannot tell
   that theirs did. A reviewer who can watch what the agent does after a decision can tell
   which items are planted
   ([ADR-005](0005-adapters.md#4-planted-tickets-never-touch-the-agent)), which is already
   forbidden, and keeping a pair with one person does not prevent it.
3. **It works against an earlier decision.** To follow it, an application must record which
   tickets arrived together. [ADR-011](0011-changes-from-the-second-use-case.md) left the key
   out of `enqueue_for` for exactly that reason: stored with the review queue, it would record
   the pairs where a review screen could use them. ADR-005 keeps the key out of the log so that
   the log does not group them either.

The advice also leaves something out. For a submission with a key, as `ReviewedTool` makes,
**a repeat hands each ticket over again with the first name,** not with who holds it now: a
repeat with any other name is refused. In a second trial, with both tickets passed on and still
waiting, an application that stored the name each time silently took them back, and one that
ignored a ticket it already had did not.

## Decision

**Correct the advice. No code change:** `enqueue_for` stays as ADR-011 decided, and REQ-065 is
unchanged. No database change. Release with 0.3.0.

In the integration guide's rule on a named reviewer, the sentences on passing tickets on
become:

> **Pass tickets on only when you must,** by a rule that treats every ticket alike, such as
> moving all of a person's waiting tickets. **You do not need to know which tickets arrived
> together,** and should not record it for this. Keep giving `submit()` and your `reviewer`
> function the **first** name. With a key, as `ReviewedTool` uses, a repeated submission
> gives back the same tickets, still with that name, so **ignore a ticket you already have,** or
> the repeat would take it back. Expect that the new person may have met a planted error
> before. Such a second sight is left out of scores and counted as a repeat. ReviewProof cannot
> suggest a safe person: an answer about one ticket that depended on whether it is planted
> would show which it is.

The rest of the rule stays. ADR-013 is marked as amended by this record, which replaces "move
together those that arrived together".

## Alternatives not chosen

- **Pass the key to `enqueue_for`.** It would let an application follow the old advice, and
  `enqueue_for` is not released yet, so it could still change freely. It was first recommended
  when the gap was found, **before ADR-011's reason for leaving the key out had been read
  again.** It would invite storing the pairs beside the review queue, change REQ-065, and give
  nothing that anything needs. `adapters.gate` has no key to give.
- **Pass an ID shared by the tickets of one submission, or hand them over in one call.** Either
  records the same pairs.
- **Keep the advice, and tell applications to note the last key their `reviewer` function was
  asked about.** It depends on the order of two calls and on one submission at a time for each
  thread, and still records the pairs.
- **Keep the advice only for those who call `submit()` themselves.** They are told which arrived
  together, but nothing needs them to use it.

## Consequences

- No interface, requirement or database changes.
- An application that already moves such tickets together need not change: it does no harm
  in itself. Where it records which arrived together, that record must stay out of reach of
  review screens, as before.
- The advice on `main` since ADR-013 was in no release.
- The fourth use case can use `enqueue_for` and drop its last workaround of this kind.
- **Not shown:** anything about real reviewers (including point 2 above), or that every
  way of choosing who gets a ticket treats real and planted alike. A rule that looked at a
  ticket's content could treat them differently, which the rule to treat all tickets the same
  already forbids.

## Checks before accepting an implementation

- The 12 cases above are tests.
- A test shows that a repeated submission with a key gives the first name again, and that an
  application which ignores a ticket it already has keeps a passed-on ticket where it was put.
- The guide says what is quoted above, its links resolve, and the validation pack's checks and
  traceability matrix pass.
- A copy of the fourth use case, with a package built from the new code, keeps no key with its
  tickets, passes them on one by one using `enqueue_for`, and passes its checks and tests.

## How the implementation was checked

- No file under `src/` changed.
- The 12 cases are tests, and so is the repeated submission. Three faults were put into a
  copy of the source to see whether they fail: a routing figure that counts nothing, a paused
  call woken by a decision on either item, and a repeat that no longer gives the name. **At
  first the second went unnoticed by these tests,** because each case decided both items before
  looking. A check was added that the call still waits while only the planted item is decided.
  All three faults then failed.
- The whole suite: 2,331 passed and 1 was skipped (the test for LangGraph on Python 3.10),
  on one Windows machine. The record made from that run shows all 67 requirements passed. The
  traceability matrix is up to date, and the guide's text matches the quotation above.
- A copy of the fourth use case, with a package built from this code, keeps no key with its
  tickets and passes them on one at a time using `enqueue_for`. All 23 checks on its simulated
  weeks and its 74 tests passed. In those weeks 4 of 44 pairs were decided by two different
  people, where there had been none of 47. A check and a test that expected pairs to stay with
  one person were changed. Its new test of a repeated submission fails if the application
  stores the name every time. Who decides what changed, so its decisions and counts differ
  from the earlier build's. It still files each kept edit under the key that `settle()` returns
  after a decision, as the guide's code for edits does.
- Reviewers were simulated. Nothing here was tried with people.

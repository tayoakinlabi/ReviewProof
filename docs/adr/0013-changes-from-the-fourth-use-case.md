# ADR-013: Changes from the fourth use case

- **Status:** Accepted
- **Date:** 2026-11-28
- **Amended:** 2026-11-29 (advice on passing tickets on, by
  [ADR-014](0014-passing-tickets-on.md))

## Context

A fourth use case let only qualified reviewers check live work, with release 0.2.0 and Pydantic
AI 2.76.0, on made-up data with simulated reviewers. **It was not used with real data, real
reviewers or a real queue.** Checking its findings against today's code found worse cases of
the first.

ReviewProof keeps one **version on record** for each queue's AI system. Each instance of
`Oversight` also holds the version in the settings it was opened with. The first finding comes
from the two being allowed to differ.

1. **Which version counts depends on who opened ReviewProof last, or who is asking.** Each row
   was run on invented data. The log verified wherever it was checked.

   | Case | What happened |
   | --- | --- |
   | **a. Opening records a change** | With prompt 2 on record, each of these, using settings that name prompt 1, recorded a return to prompt 1 and cancelled every pass: opening and nothing else; `gate_status()`; `rp qualify status`; asking for a void with `rp plant void`; and `call_status()`, which an agent's tool calls when it checks a paused action. A settings file naming a version never used, as a typing mistake would, did the same through `rp qualify status` |
   | **b. A process left open submits** | A process opened before the change submits afterwards. Its items are labelled prompt 1, **no change is recorded,** and a reviewer who passed only under prompt 2 still counts as qualified |
   | **c. A process left open qualifies** | A reviewer sits a session through that process after the change. **It reports them as qualified,** with prompt 2 on record. An application that asks it lets them decide an item proposed under prompt 2. A process opened with the current settings says they need requalification |

   Cases b and c were confirmed with release 0.2.0 too. **They let someone count as qualified
   who should not.** Case b breaks the requirement to record every change, including a return
   to an earlier version (REQ-030). Case c breaks the rule that a pass counts only under the
   **current** version ([ADR-006](0006-qualification.md#who-is-qualified)): the code compares
   a session with the version of whoever asks. The use case did not meet them, because each of
   its steps started a new process with one settings file. Its first account of this finding,
   that it could only cancel passes, was wrong.

   One more: after updating the settings file, `rp system register` ends with an error,
   "nothing that identifies the context changed". Opening had already recorded the change, so
   the command never lists who must requalify.
2. **Nothing shows afterwards that someone not qualified decided live work.** ReviewProof does
   not stop them, and its report says nothing about qualification. With the application's own
   check broken on purpose, no report showed it.
3. **A call proposed under an old version can be decided and run after a change,** here by
   someone with no pass. `status()` answers only for one version, and asking about the old one
   meant opening old settings, which causes case 1a.
4. **A resume stops if the application's `reviewer` function gives a new name** after a ticket
   is passed on. The documentation requires the same name. The error is the same whether the
   target, the content or the reviewer differs.
5. **Passing a waiting ticket on can show a planted error the new person has met.**
   ReviewProof chose it as one the **named** person had not. In the use case's two weeks, all
   3 second sights came this way.

Also met: installing Pydantic AI 2.76.0 on Windows failed in a deeply nested folder, because
some of its files then had paths of 260 characters or more.

## Decision

**No database change.** Release timing is [asked below](#release).

### 1. The version on record

**Which actions record a change:**

| Action | Records a change if its settings name another version |
| --- | --- |
| The first time a queue is opened | Records the first version, as now |
| Submitting a **new** item | **Yes.** The application is producing work with that version |
| `register_system()` and `rp system register` | **Yes.** This is the way to record one on purpose |
| Opening, otherwise | **No.** Now it does |
| Everything else, including showing, deciding, executing, repeating a keyed submission, qualification, voiding and every other `rp` command | **No** |

- **Every new submission is compared with the record,** not only a process's first. So an
  older process that is still running records the return to its version, and passes lapse.
  Two versions submitting to one queue change the record each time they alternate. That is
  disruptive, and true: ReviewProof keeps one version for a queue. A warning is logged, which
  says an earlier version is submitting again when it is one.
- A change is recorded in the same transaction as the item that caused it.

**Qualification goes by the record, whoever asks:**

- `status()` says **qualified** only for a pass in a session held under the version on record,
  started after the latest change, with its mark still met. **And the asking instance's
  settings must name that version.** If they do not, it never says qualified, and its answer
  says that the settings differ. It records nothing.
- `rp qualify status` with settings that differ says so, naming the version on record and the
  one in the file, and exits with status 2.
- A session is **started** only with settings that name the version on record. Otherwise it is
  refused, and the message says to register the change or correct the file. A session already
  started can be answered and finished with any settings, and its entries keep the session's
  version.
- A void's log entry carries the version on record.

**Registering:** `register_system()` compares with the record, so it works whether the settings
file was updated before or after. `rp system register` with no new values records what the file
says, if that differs from the record, and lists who must requalify.

**How to change the version,** in the guides: stop every program that submits with the old
version; update the settings file; run `rp system register`; requalify; then start submitting.
While the old version is still submitting, passes for the new one will not last.

### 2. The report says who decided without a pass

For each queue and the report's period, the HTML report gains, worked out from the verified log
and the records behind it, not from `status()`:

- **"Live decisions by a reviewer with no pass that counted at the time"**, and
- **"Live decisions on items proposed under an earlier version than the one then on record"**
  (finding 3).

The first says **"not checked: no qualification session is on record for this queue"**, never
0, when there is none. When above 0, a note says: your procedures decide who may review without
a pass; if they require one, check how your application enforces it. Both count real and
planted items alike, name nobody, and are not thresholds: nothing is marked as a breach. A pass
counts at a decision by the same rule as `status()`: voids and changes up to that entry only. A
later void does not change an earlier count.

New requirement **REQ-067** for the two figures. The CSV table does not carry them.

### 3. Old-version items: guidance only

ReviewProof goes on running a decision on an item proposed under an earlier version. The guides
gain: decide in your procedures what happens to items still waiting at a change. **The strictest
choice is to hold them for someone qualified on the new version.** With decision 1, a process
with old settings answers "not qualified" and records nothing.

### 4. The refusal says what differs

A repeated key that does not match says which differ, of **the target, the content and the
reviewer**, without giving any value or name. If the reviewer differs, it adds: "a reviewer
function must give the same name every time, even after a ticket is passed on." The comparison
is with the real item, as now, so it says nothing about planted ones.

### 5. Passing tickets on: guidance only

The integration guide's rule on a named reviewer gains: pass tickets on only when you must; move
together those that arrived together; keep giving `submit()` and your `reviewer` function the
first name; expect that the new person may have met a planted error. Such a second sight is left
out of scores and counted as a repeat, and 0.3.0's report counts planted items shown to someone
else ([ADR-012](0012-changes-from-the-third-use-case.md)). **ReviewProof cannot suggest a safe
person:** any answer about one ticket that depended on whether it is planted would show which
it is.

*[ADR-014](0014-passing-tickets-on.md) replaces "move together those that arrived together".*

The Pydantic AI guide gains one line on Windows path length. Its advice not to resume a stopped
run stays: it is the cautious one.

## Release

**Decided:** with 0.3.0, with the warning below added to the guides now. The maintainer approved
that with this record, knowing what follows.

On 28 November 2026 the maintainer decided not to release a fix for finding 1 early. **That
decision rested on a wrong account:** that it could only cancel passes. Cases 1b and 1c show
otherwise, so the question is put again.

- Both need a process with out-of-date settings still running after a change.
- Neither lets a reviewer with no pass at all count as qualified. 1b lets a pass for the new
  version cover old-version items; 1c lets a pass sat through the old process count there.
- ReviewProof reports qualification and blocks nobody. Release 0.2.0 is a pre-release, not for
  production use.

**Recommendation: release with 0.3.0, and add this warning to the qualification and
integration guides now,** when this record is pushed:

> **With release 0.2.0, restart everything when your AI system's version changes.** A process
> still running with old settings can report a reviewer as qualified when they are not, and
> its new items are not recorded as a change. Opening ReviewProof with old settings, even with
> `rp qualify status`, cancels every pass. So: stop every program and scheduled job that uses
> ReviewProof, including review screens and `rp` commands; update the **one** settings file
> they all read; then start them again, and only then qualify reviewers. Do not run two
> versions on one queue. If a program with old settings may have run after a change, restart
> everything and requalify the reviewers it served.

It will not show on the documentation that release 0.2.0 links to.

## Alternatives not chosen

**For the version:**

- **Only stop status checks and other read commands from recording.** It leaves cases 1b and
  1c, and agents' own calls.
- **Compare only a process's first submission.** It leaves case 1b for a process that has
  already submitted.
- **Refuse to open, or to submit, with an earlier version.** A forgotten process would then
  stop real work, which ReviewProof avoids elsewhere. It also cannot tell a forgotten process
  from a deliberate return.
- **Record changes only through `register_system()`.** An application that only edits its file
  would have new work counted under the old version, and old passes would cover it.
- **Let several versions be current on one queue.** It would suit a gradual rollout, but needs
  a new design for qualification and a database change. Use a queue for each meanwhile.

**For the other findings:**

- **Refuse decisions by unqualified reviewers.** It applies to real and planted alike, so it
  would give nothing away, but it changes [ADR-006](0006-qualification.md)'s choice to block
  nobody, and needs a design for passing work on. Reconsider with experience of real use.
- **Mark the report "needs attention"** for decisions without a pass. Some procedures allow
  them.
- **Let `status()` answer for a chosen older version.** It invites reviewing by a pass that has
  lapsed.
- **Offer to check a new person before a hand-over.** A refusal that only planted items cause
  shows which they are.

## Consequences

- **No database change.** `oversight.db` and `planted.db` stay at schema version 4, and
  existing logs verify as before. Records already made, including unwanted changes, stay.
- **Behaviour that changes:** opening no longer records; the first new submission does. Code
  that opened ReviewProof to record a change must submit or register. Starting a session and
  asking for status now fail, or say "not qualified", with differing settings. A script that
  runs `rp qualify start` right after editing the file must run `rp system register` first.
- Applications that never use qualification see no difference in their items' versions: each
  is still labelled with the version of the process that submitted it, and now every change
  between them is recorded.
- **Not solved:** a process with old settings still submits old-version work. ReviewProof
  records it; it cannot know which process is meant to be running. It also cannot tell that
  the settings are true to the model in use.
- The two new figures show what happened, not why. Their rule is a second copy of the one in
  `status()`, so tests must hold them together.
- Requirements: REQ-030 gains "when it is registered or a new item is submitted under it, and
  not when ReviewProof is only opened". REQ-031 gains that a session starts only with the
  version on record. REQ-034 gains "held under the version on record" and "never with settings
  that name another". The duty to keep the settings file under change control (DEP-015) says
  that its version replaces the recorded one **when a new item is submitted.** The risk of an
  unqualified reviewer carrying on (RISK-016) lists REQ-067.
- This changes [ADR-003](0003-api-shape.md#changes-to-the-ai-system)'s "the settings file wins
  when ReviewProof next opens", and [ADR-006](0006-qualification.md)'s account of who is
  qualified.
- Release 0.3.0's notes must carry the warning above for anyone upgrading, and say that **no
  outside quality specialist has reviewed these changes and they have not been tested with
  independent reviewers or on a real queue.**

## Checks before accepting an implementation

- Each row of the table under "Which actions record a change" is a test, with settings that
  name an earlier version and a version never used.
- Cases 1a, 1b and 1c are tests, including a process left open: in none of them does anyone
  count as qualified who should not, and no read or review action records a change.
- A new submission after a change records it once, in the same transaction; a replayed one
  records nothing; a submission that fails records nothing.
- `rp system register` works with the file updated before and after.
- The report's figures are tested for: no session; none without a pass; decisions before a
  pass, after one lapses by a void and by a change, and after requalifying; a later void;
  old-version items; and the report's period. At every decision in the tests, the report and
  `status()` agree.
- Each refusal names only what differs, and no value or name.
- REQ-030, REQ-031, REQ-034 and REQ-067 have tagged tests, and the validation pack's checks
  and traceability matrix pass.
- Databases made by 0.2.0 open without an upgrade, and their logs verify, including ones that
  already hold unwanted changes.
- Breaking each new safeguard makes a test fail.
- A copy of the fourth use case, with a package built from the new code, passes its checks and
  tests once its tests of the old behaviour require the new.

## How the implementation was checked

**Details settled while building it:**

- The version on record is read from the database each time it is needed, never remembered by a
  process.
- Every queue's first version is now written to the log, even one that another queue already
  has: releases up to 0.2.0 logged none then. For such a log, the report takes the version of
  the queue's first item or session.
- The second report figure says "another version than the one then on record", not "an earlier
  version": in a log made by 0.2.0, an item can carry a version that is not the older one.
- Because `rp system register` with no values can record an earlier version, it now names the
  version it recorded.
- The warning that an earlier version has been recorded again goes by the queue's own history,
  not another queue's.
- The reviewer's summary column is marked qualified only for a pass that would count: under the
  version on record and after the latest change.
- In the guides, the warning for 0.2.0 ends by saying that the rest of its section describes
  the source.

**Checks:**

- Automated tests cover the cases in the list above. At every decision in the report's tests,
  `status()` was asked just before, and the report had to agree. A database as 0.2.0 would
  write it in case 1c is recreated in a test, because the new code cannot write one.
- Breaking each of 35 safeguards in turn makes a test fail. **The first tests let five of 34
  through:** no test held a session recorded under an old version after a change, which only
  0.2.0 can write; none showed a change by itself, with the version back as it was; none
  changed the version during a session; and none had a failed session in the report. Tests were
  added for each, and for one safeguard the first list had missed.
- On 28 and 29 November 2026, databases made by release 0.2.0 from PyPI, holding cases 1b and
  1c, and then also two unwanted changes made by `rp qualify status`, were verified by the new
  code against heads that 0.2.0 had exported, reported on and added to without an upgrade, and
  verified against the same head again. The new code did not call the reviewer of case 1c
  qualified, and its report counted that reviewer's decision as made without a pass. Opening
  and asking for status added nothing.
- On 29 November, a copy of the fourth use case, with a package built from the new code, passed
  the 23 checks of its simulated weeks and its tests. Its tests of 0.2.0's behaviour were
  rewritten first: unchanged, five failed. One more passed but no longer showed anything, and
  now requires the new figure. In those weeks the report counted no decision without a pass,
  as the use case's own separate check had, and 24 on items of another version: the 24 tickets
  that had waited through the change.
- **Not checked:** whether people follow the guides, including the warning for 0.2.0, whose
  steps were not tried as a procedure on a running service; two versions deliberately running
  side by side for long; reports over very large logs; and real reviewers or real work.


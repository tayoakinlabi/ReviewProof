# Changelog

ReviewProof uses semantic versions. Before 1.0.0, any release may change the API or the
database format. Each release says what a validated user would need to retest.

## Unreleased

- Added the four use cases that led to 0.3.0's changes, in [use-cases/](use-cases/README.md).
  Their data is made up and their reviewers are simulated. They are not part of the package,
  which is unchanged. **Their planted errors are public: never use them with real reviewers.**

## 0.3.0 (2026-11-29)

Fixes what four use cases showed in 0.2.0, and adds what they lacked. Each was built with
made-up data and simulated reviewers. **Two faults matter for safety: a reviewer could count as
qualified who should not, and `rp craft` could add a defect that nobody added.**
**Pre-release: not for production use, and not pre-validated.** No outside quality or privacy
specialist has reviewed ReviewProof. **No outside quality specialist has reviewed these
changes, and they have not been tested with independent reviewers or on a real queue.** **Read
[change impact](#change-impact) before upgrading.**

### Fixed

- **A reviewer could count as qualified who should not.** In 0.2.0, a process left running
  with old settings added old-version items **without recording a change,** so passes for the
  new version still covered them; and a session sat through it after the change **made that
  process report the reviewer as qualified,** although another version was on record. Opening
  ReviewProof with old settings, even with `rp qualify status`, also cancelled every pass,
  and `rp system register` failed after the file had been updated. **While any program still
  runs 0.2.0, restart every program when the version changes**
  ([how](docs/guides/integration.md#when-your-ai-system-changes)). ReviewProof cannot
  find past cases for you. If a program with old settings may have run after a change,
  requalify the reviewers it served. See
  [ADR-013](docs/adr/0013-changes-from-the-fourth-use-case.md).
- **`rp craft` could add a defect that nobody added.** It gave each `replace` property its
  own new value without comparing the originals. Now identical identifiers get one new value
  and different ones must get different values. An identifier written two ways needs matching
  values, and one inside another whose new values are not related raises a warning.
  **Check the planted errors you drafted with 0.2.0:** every one that `rp plant list` marks
  `[from real output]`, if its handling profile replaces two or more properties. Values that
  should agree, or differ, must still do so, in the text too. Retire a faulty one and draft
  it again under a new ID. If it was used, [void it](docs/cli.md#rp-plant-void) as
  `more_than_one_defect`. **ReviewProof cannot find them:** it keeps nothing that
  identifies an original. See
  [ADR-012](docs/adr/0012-changes-from-the-third-use-case.md).
- **The LangGraph guide was wrong about failed resumes.** It said a resumed pause is not offered
  again, but one whose resume failed is. Resuming it cannot write twice; if the failure came
  before the write function was reached, it carries out the action. If you built a scheduler on
  the old wording, check it. The code is unchanged. See
  [ADR-011](docs/adr/0011-changes-from-the-second-use-case.md).

### Added

- `enqueue_for(ticket, reviewer)`, which `ReviewedTool`, `gate` and `Oversight.gate` take
  instead of `enqueue`, so that an application that names a reviewer is told who each ticket is
  for. New requirement REQ-065. See
  [ADR-011](docs/adr/0011-changes-from-the-second-use-case.md).
- The HTML report says how many planted items were shown to someone other than the reviewer
  named for them, or that this could not be checked. It names nobody, covers planted items
  only, and rests on a name the log's commitment does not cover. The CSV table does not carry
  it. New requirement REQ-066. See
  [ADR-012](docs/adr/0012-changes-from-the-third-use-case.md).
- The HTML report says, for each queue, how many live decisions were made by a reviewer with
  no qualification pass that counted at the time, or that this was not checked, and how many
  were on items proposed under another version of the AI system than the one then on record.
  It names nobody and blocks nobody. The CSV table does not carry them. New requirement
  REQ-067. See [ADR-013](docs/adr/0013-changes-from-the-fourth-use-case.md).
- `SimulatedReviewer(..., reword=[...])` names the properties a simulated edit to a correct
  proposal may change, so that a simulation does not rewrite text a reviewer never would, such
  as an incoming request. Without it, behaviour is as before. See
  [ADR-010](docs/adr/0010-changes-from-the-first-use-case.md).

### Changed

- **Only a new submission or a registration records a change of the AI system.** Opening
  ReviewProof no longer does, except a queue's first opening, which records its first
  version. Every new submission is compared with the version on record. A qualification
  session starts only with settings that name it, and `status()` never says qualified to a
  process whose settings name another; its answer has the new `settings_differ`.
  `rp system register` works whether the settings file was updated before or after, and
  records what the file says when given no new values. See
  [ADR-013](docs/adr/0013-changes-from-the-fourth-use-case.md).
- A repeated key that does not match now says which differ: the target, the content or the
  reviewer. See [ADR-013](docs/adr/0013-changes-from-the-fourth-use-case.md).
- **Show reviewers no counts of items.** A count of items waiting, in a batch, decided or saved
  can show how many items are planted, or which, whether or not planted items are in it. The
  integration guide, deployment duty DEP-003 and test script MT-004 now say so. ReviewProof
  cannot enforce it, and it has not been tested with reviewers. See
  [ADR-010](docs/adr/0010-changes-from-the-first-use-case.md).
- When a planted error was due and none could be used, the HTML report and the planted-error
  procedure now say how some can be ready while none can be used. They do not say why each
  shortage happened: that is not recorded. See
  [ADR-010](docs/adr/0010-changes-from-the-first-use-case.md).
- **`rp craft` warns about a changed classification more often.** In 0.2.0, changing any one
  free-text property silenced the warning, and it was never given if the classification was
  itself free text. Now it is given unless there is other free text and all of it was changed,
  and it names what reads as before. See
  [ADR-012](docs/adr/0012-changes-from-the-third-use-case.md).
- **New identifiers must not set planted errors apart.** The writing guide and the
  planted-error procedure advised a reserved range, which can show reviewers which items are
  planted. The demo did this too: its planted errors' numbers now come from the same format
  and range as its real ones. Its results are unchanged. The guide also covers defects that
  carry other properties with them, dates, and reading every warning. See
  [ADR-012](docs/adr/0012-changes-from-the-third-use-case.md).
- The integration guide now says how to keep reviewers' edits for a paused agent. A real and a
  planted ticket can share a key, and keeping only the latest edit for each key makes the run
  fail with nothing executed. See
  [ADR-011](docs/adr/0011-changes-from-the-second-use-case.md).
- The guides say how to change the version, what to do with items still waiting, how to pass
  tickets on, and that Windows path length can stop Pydantic AI installing. See
  [ADR-013](docs/adr/0013-changes-from-the-fourth-use-case.md) and, on passing tickets on,
  [ADR-014](docs/adr/0014-passing-tickets-on.md).

### Change impact

**No database change:** `oversight.db` and `planted.db` stay at schema version 4. A 0.2.0
installation needs no `rp init`, and heads it exported still match. The code of the gate, the
guard, and the log's storage and verification did not change. **What did change is when a
change of the AI system is written to the log.** Entries already made, including unwanted
changes, stay. **Upgrade every program that uses a queue's databases together:** one still on
0.2.0 keeps its faults. If you are upgrading from 0.1.0, read the
[change impact of 0.2.0](#change-impact-1) too.

**If you used 0.2.0, check what it may have left behind** (see Fixed): reviewers served by a
program with old settings, planted errors drafted with `rp craft`, and any scheduler that
relied on the old LangGraph wording. **Check your review screen for counts of items** too:
DEP-003 and MT-004 are stricter. Many review tools show queue sizes. If yours does and you
keep it, record that as a deviation from DEP-003 and assess what your results are worth.

**Code and scripts that may need changing:**

- Code that opened ReviewProof to record a change of version must now submit or call
  `register_system()`.
- A script that runs `rp qualify start` right after editing the settings file must run
  `rp system register` first.
- With settings that name another version than the one on record, `status()` never answers
  qualified, and sets `settings_differ`. `rp qualify status` then prints an error and exits
  with status 2.
- `register_system()` compares with the version on record, and with no values records what
  the settings say. `rp system register` now prints what it recorded.
- Code that matched the old refusal text for a reused key must be updated.
- **`rp craft` now refuses some commands that 0.2.0 accepted:** two values for one
  identifier, and one value for two. A working file from 0.2.0 that breaks this is refused:
  make the draft again. Classification drafts can raise a new warning, as can a draft with
  one identifier inside another, so a script that acknowledges a fixed list of codes will
  stop. Finished planted-error files are not changed and import as before.

No public function, argument or command option was removed. `enqueue` still works, though it
is now optional because `enqueue_for` can replace it. HTML reports have the new figures and
notes described above; the CSV table does not carry the new figures. In
`reviewproof.report.model`, `QueueReport`, which a built report holds, has two new required
fields, `routing` and `standing`, ahead of `reviewers`: change any code that creates one
itself or relies on the order of its fields.

**If you adapted the validation pack:** DEP-003, DEP-015, MT-004 and REQ-030, REQ-031,
REQ-034 and REQ-059 changed. REQ-065, REQ-066 and REQ-067 are new. RISK-006, RISK-007 and
RISK-016 list more. The planted-error and qualification procedures changed. Retest your review
screen, qualification and a change of version, and `rp craft` if you use it. See the design
records linked above.

## 0.2.0 (2026-11-28)

Adds metrics and reports, reviewer qualification, voiding of faulty planted errors, drafting
from exported real output, adapters for five agent libraries, and a draft validation pack.
**Pre-release: not for production use, and not pre-validated.** No outside quality or privacy
specialist has reviewed it, and the method has not been tried on a real review queue. **Read
[change impact](#change-impact-1) before upgrading.**

### Fixed

No earlier release had reporting code. This concerns only reports made from the repository's
source.

- A report on a queue, version or site whose figures rested on one reviewer with too few
  planted errors withheld their scores, but still showed their share of fast approvals,
  review time and agreement. With no planted errors at all it withheld nothing, and an alert
  about fast approvals could describe that one person. All figures about how someone
  reviewed, each part of them, and the checks made from them are now withheld. If you made
  reports from the source before this change, check who received them.

### Added

- Metrics from verified evidence: catch rate with 95% intervals, by defect class, fast
  approvals, review time, agreement, workload, and fatigue through a session.
- A one-page HTML report and a CSV report, with individual results only on request.
- Thresholds, with alerts to the QA lead by email or webhook.
- Commands: `rp init`, `rp system register`, `rp plant`, `rp report` and `rp alerts`.
- A reviewer simulator, and an end-to-end demo with synthetic data.
- First part of a [validation pack](validation-pack/README.md) to adapt: intended-use and
  risk assessment templates, numbered requirements, test scripts for your own deployment, and
  a traceability matrix generated from tagged tests, with a script that turns a test run into
  a record.
- Procedure templates in the validation pack for the planted-error program, reviewer
  qualification, and metric review with reviewer privacy rules; and
  `validation-pack/planted_records.py`, which lists who wrote, approved and retired each
  planted error, and who met a given one.
- In the validation pack, a 21 CFR Part 11 control table and a mapping to the VITAL
  framework's evidence categories. Both say what ReviewProof does not provide.
- Settings take all of VITAL's risk ratings: half steps such as `A5.5`, and the adjusted
  categories `moderate` (the same as `medium`), `very_high` and `critical`. Very High and
  Critical take the top default planted share. No rating from A1 to A10 that 0.1.0 accepted
  gets a different share. See [ADR-007](docs/adr/0007-vital-ratings.md).
- Voiding a faulty planted error, which leaves all its results out of scores, catches and
  misses alike: `rp plant void`, `void-confirm` and `void-cancel`. It takes two people, is
  permanent, and is recorded in the log. Reports show what was left out beside the figures,
  a "Voided results" check flags a void that hides a breach or too large a share (setting
  `voided_share_max`), and a qualification pass counts only while its mark is met without
  voided planted errors. See [ADR-008](docs/adr/0008-voiding-planted-errors.md).
- Drafting planted errors from real agent output: `rp craft start`, `defect`, `check` and
  `finish` turn an item you export into a planted-error file, replacing identifiers, shifting
  dates, stopping listed details and a second defect, and recording who confirmed the original
  and who checked for real data. **It cannot make an item anonymous.** `planted.db` is now at
  schema version 4. See [ADR-009](docs/adr/0009-planted-errors-from-real-output.md).
- Settings: optional `reporting` and `alerts` sections, and per-queue `thresholds`.
- Qualification sessions: planted errors and correct items, a pass mark fixed in advance,
  and each reviewer's status for the current version of the AI system (`rp qualify`).
- For agents that pause and resume: `submit(..., key=...)` is safe to repeat, and
  `settle()`, `call_status()` and `execute_call()` connect a decision to the paused call.
  `reviewproof.adapters.tool.ReviewedTool` wraps a write tool. See
  [ADR-005](docs/adr/0005-adapters.md).
- LangGraph adapter, as the optional extra `reviewproof[langgraph]`: `ReviewStep` gives each
  reviewed tool call its own step. See the [guide](docs/guides/langgraph.md).
- OpenAI Agents SDK adapter, as `reviewproof[openai-agents]`: `ReviewTools` builds the
  reviewed function tools. See the [guide](docs/guides/openai-agents.md), starting with
  what the SDK sends as traces by default.
- Pydantic AI adapter, as `reviewproof[pydantic-ai]`, for Python 3.11 or later. **A failed
  reviewed tool raises `RunStopped`, which `except Exception` does not catch.** See the
  [guide](docs/guides/pydantic-ai.md).
- Strands Agents adapter, as `reviewproof[strands]`. **`ReviewTools` must be passed in
  `Agent(hooks=[...])`,** and background tasks must be off. See the
  [guide](docs/guides/strands.md).
- Microsoft Agent Framework adapter, as `reviewproof[agent-framework]`, for Python 3.11 or
  later. **Runs need a session, and a failed reviewed tool raises `RunStopped`, which
  `except Exception` does not catch.** See the [guide](docs/guides/agent-framework.md).

### Change impact

**This release needs new database schemas: version 4 of `oversight.db` and version 4 of
`planted.db`.** It refuses to write to databases made by 0.1.0 until you run `rp init`, so
installing it changes nothing in your records by itself. **Back up both databases first.** If
you have upgraded a database with this repository's source before, you may need to run
`rp init` again. The upgrade rebuilds the log table, replaces the column that holds a
queue's risk category, keeping the old one unused, adds the void records, and adds an empty
provenance column to planted errors. Stored values and hashes do not change, and heads exported
by 0.1.0 still match. After it, 0.1.0 cannot open the databases. A validated user should run
`rp verify` with a previously exported head before and after, retest the gate, guard and log,
and check each queue's planted share.

**A `vital_base_risk` above `A10`, such as `A11` or `A55`, is now refused.** 0.1.0 accepted
it and gave it the top share. Correct such settings before installing.

**If you adapted the validation pack from the repository before this release, assess its new
REQ-005.** It now says that ReviewProof never reads a queue or its databases to make a planted
error, because a file you export may hold items that were submitted for review. If you use
`rp craft`, first meet deployment duty DEP-020.

The new figures, reports and qualification results need testing against their intended
use. See [ADR-004](docs/adr/0004-metrics-and-reports.md) and
[ADR-006](docs/adr/0006-qualification.md).

## 0.1.0 (2026-11-26)

The first release with working code: the safety core. **Pre-release: not for production use.**

### Added

- `Oversight` with `submit`, `shown`, `decided`, `execute` and `feedback`, and `initialise` to
  create the two databases.
- A gate that mixes approved planted errors into a queue at random, by risk tier.
- An execution guard that blocks planted errors and runs nothing when a check fails.
- A hash-chained, append-only event log, and `rp verify`.
- A planted-error library with YAML and JSON import, QA approval, an authoring guide and
  drafting helpers.
- Step-trace and review-context capture, and requalification flags when the AI system changes.
- Adapters for a plain approval function and a proposal function.

### Not included

- Metrics, reports, alerts, qualification sessions, a LangGraph adapter and the validation pack.

### Change impact

0.0.0 was a placeholder with no working code, so there is nothing to retest or migrate. Anyone
evaluating 0.1.0 should run the environment test in the
[integration guide](docs/guides/integration.md#test-it-in-your-own-environment) against their
own review screen and target system.

Databases created from earlier unreleased copies of the source code are not supported: create
new ones.

## 0.0.0 (2026-11-26)

Placeholder that reserved the package name.

# UC4: event catering kitchen orders, with reviewer qualification and Pydantic AI

A personal use case. A scripted agent proposes a kitchen order from a client's booking and
message, **pauses** for review, and resumes later from saved state. **Only reviewers who have
passed a qualification session may review live orders.**
[ReviewProof](https://pypi.org/project/reviewproof/0.3.0/) runs the sessions, mixes planted
errors into the live queue and decides what may be written.

**Read this first.**

- **Everything is made up:** clients, dishes, numbers and rules. **The rules are not food safety
  or allergen guidance,** nor any caterer's procedure. **No AI model is used, and no API key is
  needed.**
- **The reviewers are simulated.** Session answers are scripted, and live reviews behave as
  programmed. No figure or pass here is a result about people, and nothing shows that a session
  predicts how someone reviews. The pass mark is not advice.
- **52 of the 58 planted errors were made by program.** They are likely to be easier and more
  alike than ones people write.
- **No independent approval or void happens** when one person does everything. The IDs
  `uc4-approver`, `uc4-qa-2` and `uc4-qa-3` only satisfy the software, which cannot tell who is
  typing.
- **These planted errors are public. Never use them with real reviewers.**
- **Nobody has tried to tell the planted items apart.** Tests check particular giveaways only.
- **Release 0.2.0, on which this was first built, could report a reviewer as qualified who
  should not be** ([ISSUES.md](ISSUES.md), Q-1). 0.3.0 fixes it. Give every program one
  settings file, and record a change of AI version before the next qualification session.
- ReviewProof 0.3.0 is a pre-release, not for production use. No outside quality specialist has
  reviewed it. This project was built on 0.2.0 and moved to 0.3.0 on Nov 29, 2026
  ([DESIGN.md](DESIGN.md), section 12).

## Set up

**Python 3.11 or later.** Run these commands in this folder. This project installs **published
packages** from PyPI, at the versions in `requirements.txt`, not the source in this repository.

**On Windows, keep this folder's path short.** `pydantic-ai-slim` holds files deep in its own
folders, and in a deeply nested folder `pip` failed with "No such file or directory": the
260-character path limit. A shorter path worked.

```bash
python -m venv .venv
source .venv/bin/activate          # Windows PowerShell: .venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt -r requirements-dev.txt
```

Pydantic AI's instrumentation is not set up. Each program also refuses and records connections
to other computers through Python's `socket` module.

## Use

```bash
python -m uc4.simulate runs/weeks-1    # two simulated weeks, then the checks and reports
python -m uc4.checks runs/weeks-1      # run the checks again
python -m uc4.planting runs/remade     # remake the 58 planted errors
pytest                                 # four to eight minutes on one laptop
```

Each run needs a new folder. Open `runs/weeks-1/report.html` to read the report.

`uc4.simulate` starts each step of [the story](uc4/story.py) as a separate program. One can also
be run alone on a folder it set up, in order: `python -m uc4.stages STEP RUN-FOLDER`.

## How it works

| Step | What happens |
| --- | --- |
| Qualification | A session of 10 planted errors and 5 correct items, answered by script |
| Intake | One agent run for each order. It calls `send_kitchen_order`; the run pauses, ReviewProof's `ReviewTools` sends the call to review, and the messages and pause are saved to `agent.sqlite`. Tickets go only to qualified reviewers, in turn |
| Review | Waiting tickets move away from anyone no longer qualified. Each qualified reviewer decides theirs; qualification is checked before each ticket is shown and again before the decision is recorded. If nobody is qualified, the tickets wait |
| Resume | After all of a day's reviews, paused runs whose real order is decided are resumed. The guard writes an approved or edited order once; after a rejection the agent is told only that it was not approved |
| QA | Two planted errors are voided, and the AI system's prompt version changes |

| File | Holds |
| --- | --- |
| `uc4/rules.py`, `uc4/cases.py` | The invented rules, and 300 different correct orders |
| `uc4/planting.py`, `planted/` | The recipe for the 58 planted errors, and the files |
| `uc4/qualify.py` | Who may review, and the scripted sessions |
| `uc4/agent.py` | The Pydantic AI agent, with a script in place of a model |
| `uc4/desk.py` | The review application's own tickets, holders, edits and paused runs |
| `uc4/story.py`, `uc4/stages.py`, `uc4/simulate.py` | The two weeks, step by step |
| `uc4/app.py` | Setup, the one place ReviewProof is opened, the pretend kitchen and the connection block |
| `uc4/audit.py` | A second opinion, from the log, on who was qualified when |
| `uc4/checks.py` | What the finished weeks must show |
| [DESIGN.md](DESIGN.md), [ISSUES.md](ISSUES.md) | What was approved and changed, and problems found |

**Reviewers must have no access to a run folder.** The review application's own file holds the
tickets and the content of planted items beside real ones.

## What the checks cannot tell you

A program checks each order against the rules. **Whether a reply adds something no record shows
is judged by a person,** except that an exact match with one of the agent's two wordings passes.
Nobody but the author has judged the rules or the planted errors.

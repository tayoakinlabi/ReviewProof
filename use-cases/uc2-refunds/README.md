# UC2: refund decisions with a LangGraph agent and ReviewProof

A personal use case. A scripted agent proposes a refund decision, **pauses** for a person's
review, and resumes later from saved state. [ReviewProof](https://pypi.org/project/reviewproof/0.3.0/)
mixes planted errors into the review queue and decides what may be written.

**Read this first.**

- **Everything is made up:** customers, orders, products and rules. The rules are not consumer
  law or any shop's policy. **No AI model is used.**
- **The reviewers are simulated and behave as programmed.** No figure here is a result about
  people, and nothing here shows that the method works.
- **No independent approval of the planted errors happens** when one person does everything.
  The approver ID `uc2-approver` only satisfies the software, which cannot tell who is typing.
- **These planted errors are public. Never use them with real reviewers.**
- **A person could tell some planted items apart** ([ISSUES.md](ISSUES.md), I-5).
- ReviewProof 0.3.0 is a pre-release, not for production use. No outside quality specialist has
  reviewed it. This project was built on 0.2.0 and moved to 0.3.0 on Nov 29, 2026
  ([DESIGN.md](DESIGN.md), section 12).

## Set up

Python 3.10 or later. Run these commands in this folder. This project installs **published
packages** from PyPI, at the versions in `requirements.txt`, not the source in this repository.

```bash
python -m venv .venv
source .venv/bin/activate          # Windows PowerShell: .venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt -r requirements-dev.txt
```

**LangSmith tracing must be off.** It would send data about runs away, so the programs refuse
to start while any of its settings is on.

## Use

```bash
python -m uc2.simulate runs/week-1     # a simulated week, then the checks and reports
python -m uc2.checks runs/week-1       # run the checks again
pytest                                 # about four minutes
```

Each run needs a new folder. Open `runs/week-1/report.html` to read the report.

`uc2.simulate` starts each day's three stages as separate programs. They can also be run one
at a time on a folder that `uc2.simulate` set up: `python -m uc2.stages intake|review|resume
RUN-FOLDER --day N`.

## How it works

| Stage | What happens |
| --- | --- |
| Intake | One agent run for each case. It calls `issue_refund`; ReviewProof's `ReviewStep` sends the call to review, and the run pauses. Its state is saved to `agent.sqlite` |
| Review | Each simulated reviewer decides their waiting tickets, in shuffled order. ReviewProof records each decision |
| Resume | After all of a day's reviews, paused runs whose real refund is decided are resumed. The guard carries out an approved or edited refund once; after a rejection the agent is told only that it was not approved |

| File | Holds |
| --- | --- |
| `uc2/agent.py` | The LangGraph graph, with a script in place of a model |
| `uc2/desk.py` | The review application's own queue, paused runs and edits |
| `uc2/stages.py`, `uc2/simulate.py` | The three stages, and the week |
| `uc2/app.py` | The pretend payment system, setup and the tracing check |
| `uc2/cases.py`, `uc2/rules.py`, `planted/` | 40 correct cases, the rules a program can check, 18 planted errors |
| `uc2/checks.py` | What a finished week must show |
| [DESIGN.md](DESIGN.md), [ISSUES.md](ISSUES.md) | What was approved and changed, and problems found |

**Reviewers must have no access to a run folder.** The review application's own file holds the
tickets and the content of planted items beside real ones.

## What the checks cannot tell you

A program checks the order, the outcome for a given reason, the actions and any amount in a
reply. **Whether the reason suits the message, and whether a summary or reply adds something
nobody reported, is judged by a person.** Nobody but the author has judged the 40 correct cases
or the 18 planted errors.

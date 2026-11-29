# UC3: freight invoice approval with `rp craft` and the OpenAI Agents SDK

A personal use case. A scripted agent proposes what to pay on a carrier's invoice, **pauses**
for a person's review, and resumes later from saved state.
[ReviewProof](https://pypi.org/project/reviewproof/0.3.0/) mixes planted errors into the review
queue and decides what may be written. The planted errors were drafted with its `rp craft`
command from a made-up export.

**Read this first.**

- **Everything is made up:** carriers, people, numbers and rules. The rules are not any
  company's terms or procedure. **No AI model is used, and no API key is needed.**
- **The reviewers are simulated and behave as programmed.** No figure here is a result about
  people, and nothing here shows that the method works.
- **Nobody has done the two checks `rp craft` asks for** (that each original was correct, and
  that each finished item was read). The files record `stand-in-nobody-checked`. The tool also
  labels them "from real output", though the export is made up.
- **No independent approval of the planted errors happens** when one person does everything.
  The approver ID `uc3-approver` only satisfies the software, which cannot tell who is typing.
- **These planted errors are public. Never use them with real reviewers.**
- **Nobody has tried to tell the planted items apart.** Tests check particular giveaways only.
- **The planted errors were drafted with release 0.2.0,** whose `rp craft` could add a defect
  nobody intended ([ISSUES.md](ISSUES.md), I-1). With 0.3.0 the recipe remakes the same 18,
  apart from the time and tool version. That is a program's comparison, not a person's check.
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

**By default the OpenAI Agents SDK sends traces, with tool inputs, to OpenAI.** Each program
here turns that off before anything runs, and also refuses and records connections to other
computers through Python's `socket` module.

## Use

```bash
python -m uc3.simulate runs/week-1     # a simulated week, then the checks and reports
python -m uc3.checks runs/week-1       # run the checks again
python -m uc3.drafting runs/remade     # remake the 18 planted errors with rp craft
pytest                                 # about eight minutes on one laptop
```

Each run needs a new folder. Open `runs/week-1/report.html` to read the report.

`uc3.simulate` starts each day's three stages as separate programs. They can also be run one
at a time on a folder that `uc3.simulate` set up: `python -m uc3.stages intake|review|resume
RUN-FOLDER --day N`.

## How it works

| Stage | What happens |
| --- | --- |
| Intake | One agent run for each invoice. It calls `post_payment`; the SDK pauses, ReviewProof's `ReviewTools` sends the call to review, and the run's state is saved to `agent.sqlite` |
| Review | Each simulated reviewer decides their waiting tickets, in shuffled order. ReviewProof records each decision |
| Resume | After all of a day's reviews, paused runs whose real payment is decided are resumed from their newest state. The guard posts an approved or edited payment once; after a rejection the agent is told only that it was not approved |

| File | Holds |
| --- | --- |
| `export.json`, `handling.yaml` | The made-up export and how `rp craft` treats each field |
| `uc3/drafting.py`, `planted/` | The recipe for the 18 planted errors, and the files it makes |
| `uc3/cases.py`, `uc3/rules.py` | 150 different correct cases, and the rules a program can check |
| `uc3/agent.py` | The SDK agent, with a script in place of a model |
| `uc3/desk.py` | The review application's own queue, paused runs and edits |
| `uc3/stages.py`, `uc3/simulate.py` | The three stages, and the week |
| `uc3/app.py` | The pretend finance system, setup, tracing and the connection block |
| `uc3/checks.py` | What a finished week must show |
| [DESIGN.md](DESIGN.md), [ISSUES.md](ISSUES.md) | What was approved and changed, and problems found |

**Reviewers must have no access to a run folder.** The review application's own file holds the
tickets and the content of planted items beside real ones.

## What the checks cannot tell you

A program checks the shipment paid, the problem named, the decision, the amount, the actions
and any amount a reply says will be paid. **Whether a summary or reply adds something no record
shows, or leaves out why money was taken off, is judged by a person.** Nobody but the author has
judged the rules, the export or the 18 planted errors.

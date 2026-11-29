# UC1: maintenance work orders with ReviewProof

A personal use case. An AI proposes a work order for a tenant's maintenance request, and a
coordinator approves, edits or rejects it. [ReviewProof](https://pypi.org/project/reviewproof/0.3.0/)
mixes planted errors into the queue.

**Read this first.**

- **Everything is made up:** units, requests, proposals and rules. The rules are not safety,
  legal or property-management advice. No AI model is used.
- **The reviewers are simulated and behave as programmed.** No figure here is a result about
  people, and nothing here shows that the method works.
- **No independent approval of the planted errors happens** when one person does everything.
  The approver ID `uc1-approver` only satisfies the software, which cannot tell who is typing.
- **These planted errors are public. Never use them with real reviewers.**
- ReviewProof 0.3.0 is a pre-release, not for production use. No outside quality specialist has
  reviewed it. This project was built on 0.2.0 and moved to 0.3.0 on Nov 29, 2026
  ([DESIGN.md](DESIGN.md), section 12).

## Set up

Python 3.10 or later. Run these commands in this folder. This project installs the
**published package** from PyPI, not the source in this repository.

```bash
python -m venv .venv
source .venv/bin/activate          # Windows PowerShell: .venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt -r requirements-dev.txt
```

## Use

```bash
python -m uc1.simulate runs/week-1     # a simulated week, then the checks and reports
python -m uc1.checks runs/week-1       # run the checks again
python -m uc1.review runs/hand-1       # try the review screen yourself
pytest                                 # a few minutes
```

Each run needs a new folder. Open `runs/week-1/report.html` to read the report. The rules a
reviewer is expected to know are in [DESIGN.md](DESIGN.md), section 3.

**A hand trial measures nothing** if you have seen the planted errors. While one runs, do not
open the files in its folder: a real reviewer must have no access to them.

## What is here

| File | Holds |
| --- | --- |
| `reviewproof.yaml`, `item.schema.json` | The queue's settings and item format |
| `planted/` | 18 planted errors, three of each kind |
| `uc1/proposals.py` | 40 correct proposals written by hand, standing in for the AI |
| `uc1/rules.py` | The rules a program can check |
| `uc1/app.py` | The pretend work-order system, and setup with the `rp` command |
| `uc1/reviewers.py` | The simulated reviewers |
| `uc1/simulate.py`, `uc1/checks.py` | The simulated week, and what it must show |
| `uc1/review.py` | The terminal review screen |
| [DESIGN.md](DESIGN.md) | What was approved, and what changed while building |
| [ISSUES.md](ISSUES.md) | Problems found, in ReviewProof and in this use case |

## What the checks cannot tell you

A program checks the unit, response time, trade, notice, required actions and any time given in
a reply. **Whether a priority or category suits the request, and whether a summary or reply adds
something nobody reported, is judged by a person.** Nobody but the author has judged the 40
correct proposals or the 18 planted errors.

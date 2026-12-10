# Five-Minute Demo Script

This script presents the **current phase only**. It demonstrates the
implemented sample workflow; it does not claim that every rule or the complete
tournament-management system is finished.

## Preparation

Use the synthetic dataset only. It has 16 fictional teams and 80 eligible main
players; it does not represent the official team roster.

```powershell
python examples\generate_demo_data.py --overwrite
python examples\run_demo.py --data-dir C:\Temp\cs084-demo-recording
```

The destination must be new or empty. The demo runner refuses to overwrite a
non-empty directory. It uses `CS084_DATA_DIR` internally and does not change
the project's normal `data\` state. The sample tournament completes weighted
seeding, four groups, round-robin results, a map dispute and replay, an
eight-team bracket, and a champion payout.

The verified runner output named `DEMO01` as champion and printed a final
payout statement. The teams, results, ratings, and payout inputs are synthetic;
this is an integration demonstration, not official tournament data.

For the recording, inspect the completed data without rerunning the setup:

```powershell
$env:CS084_DATA_DIR = "C:\Temp\cs084-demo-recording"
python main.py --help
python main.py workflow-status
```

## 0:00–0:35 — Project structure and CLI

Show `README.md`, the `modules\` layout and `python main.py --help`. Explain
that this is a Python 3.10+ command-line application using CSV persistence.
Point out that the sample data is synthetic and that `CS084_DATA_DIR` isolates
the run from production/project CSVs.

## 0:35–1:15 — Registration and eligibility (BR-01)

```powershell
python main.py list-teams
python main.py check-team DEMO01
```

Show the five-player roster in `examples\demo_data\players.csv` and explain
the age, roster-lock, substitute and forfeiture checks. The demo run has locked
all rosters before seeding.

## 1:15–2:00 — Weighted seeding and groups (BR-02)

```powershell
python main.py list-seeds
python main.py list-groups
```

Explain the 60/40 rating/qualifier score and the 16-team, four-group snake
draft. Organisation values are fictional and distinct; conflict resolution is
covered by automated tests, not by fabricated sample conflicts.

## 2:00–3:00 — Group maps and dispute replay (BR-03, BR-05, BR-08)

```powershell
python main.py list-map-results DEMO-G-01
python main.py list-disputes --match DEMO-G-01
python main.py show-dispute DISPUTE_ID
```

Explain that the disputed map has both the superseded result and replay attempt
in the CSV audit history. The standings use the actual replayed map outcomes.
An upheld group replay is allowed before bracket generation; bracket replay is
blocked because no official downstream correction map was supplied.

## 3:00–4:00 — Bracket and workflow

```powershell
python main.py show-bracket
python main.py workflow-status
```

Show how results populate ready matches and how the upper finalist has a
one-map Grand Final advantage. Identify that the group-stage third-place teams
are exposed as unrouted lower entrants because the assignment's official
loser-route map is absent.

## 4:00–5:00 — Current-phase payout and next phase

```powershell
python main.py team-report DEMO01
python main.py prizes 5000000
```

Explain the organisation cap, top-five player map selection, substitute
weighting, gross-based TDS, fines-before-splitting and 30-day payout timing.
The listed placement percentages allocate 94%; the remaining 6% is shown but
not distributed. Close by stating that these payout paths are implemented
with known tax/order ambiguities, then preview the future roadmap in
`docs\submission_readiness.md`.

## Future work (not part of this phase demo)

The next phases will resolve the official bracket map and payout decisions,
complete safe bracket correction after disputes/disqualifications, finalize
scheduling fairness and workflow enforcement, expand integration testing,
then record and upload the final submission video.

## Video link

**Actual demo video:** Add the team's uploaded video URL after recording. No
video has been recorded or uploaded by this project workflow.

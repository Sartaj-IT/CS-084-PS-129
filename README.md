# CS-084-PS-129

## Esports Tournament Bracket, Seeding and Prize Split Engine with Penalties

**Team:** CS-084
**Problem statement:** PS-129
**Language:** Python 3.10+

## Project overview

This repository is being developed in phases. The current phase delivers a
Python command-line prototype for the tournament rules implemented so far. It
covers core registration and eligibility, weighted seeding and groups,
standings, selected bracket and match operations, penalties, dispute and map
records, scheduling inputs, and payout calculations. It is not a claim that
the complete tournament-management system or every BR-01–BR-12 requirement is
finished.

The program uses only the Python standard library at runtime. `pytest` is used
for development and validation.

By default, runtime CSVs are stored in the repository's `data\` folder. Set
`CS084_DATA_DIR` to use another directory; this is useful for safe demos and
isolated CLI workflows without changing project data.

## Current phase

Implemented modules, CLI commands, and verified rule coverage are described in
[docs/design_document.md](docs/design_document.md) and summarized requirement
by requirement in [docs/submission_readiness.md](docs/submission_readiness.md).
The current-phase boundary is important: several rules have a working core but
still need official routing data, clarified decisions, or broader integration.

The [decision log](docs/decision_log.md) records assumptions, known limits, and
questions to resolve before later phases.

## Project structure

```text
main.py
config.py
modules/
  registration.py
  eligibility.py
  seeding.py
  groups.py
  standings.py
  bracket.py
  matches.py
  forfeits.py
  map_results.py
  scheduling.py
  disputes.py
  penalties.py
  prize_distribution.py
  reports.py
data/
  teams.csv
  players.csv
  team_penalties.csv
  player_payouts.csv
  team_payout_summaries.csv
tests/
examples/
  generate_demo_data.py
  run_demo.py
  demo_data/
docs/
  design_document.md
  design_document.pdf
  decision_log.md
  demo_script.md
  submission_readiness.md
```

Additional CSV files for generated seeds, groups, matches, map-result history,
brackets, schedule, disputes, and match-rule events are created under `data/`
as needed.

## Installation

Install Python 3.10 or later. No third-party package is required to run the
application. To install the test runner:

```powershell
python -m pip install pytest
```

Run commands from the repository root.

## Run the application

```powershell
python main.py --help
python main.py list-teams
```

### Isolated sample tournament

The fictional sample contains 16 teams and five eligible players per team.
Generate or restore its source CSVs, then run a representative current-phase
CLI workflow in a temporary directory:

```powershell
python examples\generate_demo_data.py --overwrite
python examples\run_demo.py
```

To keep the generated tournament records for review, pass a new or empty
directory:

```powershell
python examples\run_demo.py --data-dir C:\Temp\cs084-demo-data
```

The script refuses to overwrite a non-empty target. It exercises roster locks,
weighted seeding, four groups, round-robin results, a map dispute and replay,
bracket progression, and a final payout. It does not write to the normal
`data\` directory.

### Example commands

Register a team and its players, check eligibility, then lock its roster:

```powershell
python main.py register-team T001 Falcons --sport Esports --city Pune --organisation "North Esports"
python main.py register-player P001 Aarav T001 20 --role main
python main.py check-team T001
python main.py lock-roster T001
```

Replace a substitute with at least 24 hours' notice. Timestamps use ISO-8601:

```powershell
python main.py swap-substitute T001 OLD_SUB NEW_SUB "New Substitute" 20 --requested-at 2026-12-10T12:00:00 --scheduled-at 2026-12-11T12:00:00
```

Seed by the BR-02 weighted score and generate groups:

```powershell
python main.py seed-weighted --ratings "T001=90,T002=80" --qualifier-points "T001=70,T002=100"
python main.py generate-groups --group-size 4 --num-groups 4
python main.py list-groups
```

The weighted score is `0.6 × rating-rank points + 0.4 × qualifier points`.
Provide the same team IDs in both score lists. Equal scores are ordered by team
ID. Group generation follows the snake pattern and uses deterministic swaps
when known organisations conflict. Legacy rows with blank organisation values
remain readable; blank values are treated as unknown.

Record lateness and technical pauses for a scheduled match:

```powershell
python main.py record-lateness MLATE T001 15
python main.py record-pause MPAUSE 1 11 --forfeiting-team T001
python main.py record-map-result MPLAY 1 T001
python main.py list-map-results MPLAY
```

For a map-specific dispute, include the map number. After review, an upheld
group-stage dispute supersedes that map and later maps; record the actual replay
maps to update the result and standings:

```powershell
python main.py create-dispute M001 T001 "Map one result challenged" --map-number 1
python main.py review-dispute DISPUTE_ID
python main.py uphold-dispute DISPUTE_ID ADMIN
python main.py record-map-result M001 1 T002 --source replay
python main.py record-map-result M001 2 T001 --source replay
```

An over-limit pause with no known offending team remains unresolved and blocks
later map entry. Once an official attribution is available, record the map with
`--source pause_forfeit --forfeiting-team TEAM_ID`. Bracket-stage replay is
blocked because changing a completed bracket can change all downstream routes.

Scheduling can use only supplied team-region and regional ping CSVs. The
team-region file must have `team_id,region` columns; the ping file must have
`region,server,ping_ms` columns. Pass them together:

```powershell
python main.py schedule-match MATCH_ID 2026-12-15 10:00 --team-regions regions.csv --ping-table pings.csv
```

No ping values or team regions are included in the repository. Blank header
templates are in `examples\demo_data\`.

Create a payout statement. Map counts are comma-separated `player_id=count`
entries; `--team-map-total` supplies the team's total maps for substitute
participation:

```powershell
python main.py payout T001 200000 15 --final-date 2026-12-10 --player-maps "P001=30,P002=25,P003=20,P004=15,P005=10" --team-map-total 100 --substitute-ids "P005"
```

Open disputes are checked automatically for payout holds. Use
`--anti-cheat-review` when an anti-cheat review is open.

The MVP command accepts caller-supplied playoff ratings (not group-stage
ratings) and prints the equal split and TDS calculation. No player ratings are
invented or stored in the sample roster:

```powershell
python main.py mvp --playoff-ratings "P001=18,20;P002=19,19"
```

## Test suite

```powershell
python -m pytest -v
```

The full suite also checks help parsing for every CLI subcommand. To rebuild
the design document PDF with the standard-library renderer:

```powershell
python docs\build_design_pdf.py
```

The verified full run in an isolated project copy completed with **220 passed
and 1 deprecation warning**. See
[docs/submission_readiness.md](docs/submission_readiness.md) for the phase
results and scope limits.

## Current-phase demonstration

The fictional sample and runner exercise a representative end-to-end path
without changing the normal `data\` directory. See
[docs/demo_script.md](docs/demo_script.md) for a five-minute presentation
script. The runner demonstrates implemented paths; it does not certify
unimplemented routing, fairness, or final tax decisions.

## FUTURE DEVELOPMENT PLAN

Subsequent phases will complete the remaining tournament rules, use an
authorized bracket map, strengthen dispute/disqualification recovery, finalize
scheduling fairness and payout/tax decisions, enforce workflow gates, and
expand integration testing. Final demonstration recording and submission
preparation follow those stages. See the roadmap in
[docs/submission_readiness.md](docs/submission_readiness.md).

## Current phase limitations

- Placement awards total 94% of the stated prize pool. The remaining 6% is left
  unallocated; no distribution has been invented.
- The project has no supplied official bracket progression map, regional ping
  values, or team-region assignments. The CLI accepts caller-supplied ping and
  region CSVs, but no real values are invented. Existing bracket routes cannot
  be confirmed against an absent official map, and timezone fairness needs an
  authoritative metric and team time zones.
- Individual map outcomes and replay attempts are persisted in
  `map_results.csv`. Lateness at 15 minutes automatically awards map one to the
  opponent. An over-limit pause requires an identified forfeiting team; an
  unattributed pause blocks later maps until an official attribution is
  entered.
- Upheld group-stage map disputes can be replayed only before bracket
  generation. The original and replay attempts remain in the audit history.
  Bracket map replay is blocked because the official downstream correction and
  loser-route procedure are not supplied.
- Whether organisation payouts are subject to TDS, and how fines and tax
  interact across organisation/player settlements, needs assignment
  clarification. TDS is calculated from gross player winnings; team fines are
  deducted from distributable winnings, not the taxable base.
- The assignment does not explicitly say whether TDS above the INR 10,000
  threshold applies to the whole winner share or only the excess. Current code
  taxes the whole share when it is strictly above INR 10,000.
- BR-12's strict stage order needs clarification for live events that can occur
  during earlier stages. Current gates check completed groups, bracket
  completion, open disputes and disqualification before payout, but do not
  prevent every lower-level API from running out of order.
- MVP callers must provide playoff ratings only. The source stage of ratings is
  not represented in the current input format.
- Equal-map-count player selection is deterministic by player ID. The
  assignment does not prescribe a tie-breaker.
- Player/module ownership needs confirmation by the team; no individual
  contributions are inferred.
- **5-minute demo video:** `[Add the team's actual video link here]`. No video
  link is claimed; recording and upload are submission-preparation work.

See [docs/design_document.md](docs/design_document.md),
[docs/decision_log.md](docs/decision_log.md), and
[docs/demo_script.md](docs/demo_script.md), plus the phase completion report
and future roadmap in [docs/submission_readiness.md](docs/submission_readiness.md).

# CS-084-PS-129

## Esports Tournament Bracket, Seeding and Prize Split Engine with Penalties

**Team:** CS-084
**Problem statement:** PS-129
**Language:** Python 3.10+

## Project overview

A modular, command-line tournament manager that stores tournament records in
CSV files. The project includes registration and eligibility, weighted seeding
and group allocation, standings, match and bracket progression, scheduling,
disputes, penalties, prize calculations, and payout statements.

The program uses only the Python standard library at runtime. `pytest` is used
for development and validation.

## Features

- CSV-backed team and player registration, roster locks, and substitute swaps.
- BR-02 weighted seeding and deterministic snake-draft group allocation with
  organisation conflict swaps.
- Round-robin group standings and configurable tiebreakers.
- Double-elimination brackets, including the upper finalist's one-map advantage
  in the best-of-five Grand Final.
- Lateness and technical-pause tracking, match scheduling limits, and dispute
  lifecycle management.
- Persisted penalties, prize splitting, substitute shares, TDS, payout holds,
  and idempotent payout statements.

Some assignment rules still need official data or clarification. See
[Known limitations and clarifications](#known-limitations-and-clarifications)
and the decision log.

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
docs/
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

Create a payout statement. Map counts are comma-separated `player_id=count`
entries; `--team-map-total` supplies the team's total maps for substitute
participation:

```powershell
python main.py payout T001 200000 15 --final-date 2026-12-10 --player-maps "P001=30,P002=25,P003=20,P004=15,P005=10" --team-map-total 100 --substitute-ids "P005"
```

Open disputes are checked automatically for payout holds. Use
`--anti-cheat-review` when an anti-cheat review is open.

## Test suite

```powershell
python -m pytest -v
```

## Example tournament workflow

1. Register teams and players; validate eligibility and lock rosters when the
   tournament starts.
2. Seed teams and generate groups.
3. Initialize standings, record group results, and inspect qualifiers.
4. Generate the bracket, record match results, and manage disputes or forfeits.
5. Apply penalties and create a payout statement after placement is final.

The `workflow-status` command reports stage readiness. Bracket generation and
payout orchestration enforce their prerequisite stages, while lower-level
module functions remain available for focused testing and integration.

## Known limitations and clarifications

- Placement awards total 94% of the stated prize pool. The remaining 6% is left
  unallocated; no distribution has been invented.
- The project has no supplied official bracket progression map, regional ping
  table, or team-region dataset. Existing bracket routes cannot be confirmed
  against an absent official map, and server selection/time-zone fairness need
  authoritative inputs and definitions.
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
- MVP callers must provide playoff ratings only. The source stage of ratings is
  not represented in the current input format.
- Equal-map-count player selection is deterministic by player ID. The
  assignment does not prescribe a tie-breaker.
- Player/module ownership needs confirmation by the team; no individual
  contributions are inferred.
- **5-minute demo video:** `[Add the team's actual video link here]`. No video
  link is claimed until the team records and uploads the demonstration.

See [docs/design_document.md](docs/design_document.md),
[docs/decision_log.md](docs/decision_log.md), and
[docs/demo_script.md](docs/demo_script.md).

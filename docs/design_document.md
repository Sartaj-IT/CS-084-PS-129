# Design Document

## Project

**CS-084-PS-129 — Esports Tournament Bracket, Seeding and Prize Split Engine
with Penalties**

## Architecture

The application is a Python command-line program. `main.py` parses commands
and calls focused functions from `modules/`. Modules own tournament rules;
`config.py` provides paths to CSV persistence. By default, data is stored in
`data/`; `CS084_DATA_DIR` provides a per-process override for isolated
workflows. The program has no web server, database server, or graphical
interface.

## A. Work completed in the current phase

The current phase provides a working, testable command-line prototype. It is
not the completed tournament-management system. Feature statements below
describe code that exists; the BR table and limitations identify behavior that
still needs implementation, official data, or clarification.

### Module responsibilities

| Module | Responsibility |
| --- | --- |
| `registration.py` | Team/player CSV registration and lookup |
| `eligibility.py` | Age, roster, roster-lock and substitute-swap validation |
| `seeding.py` | Manual, ranking, performance and weighted seeds |
| `groups.py` | Snake draft, organisation conflict resolution and pairings |
| `standings.py` | Group results, points, tiebreakers and qualifiers |
| `matches.py` | Match records, normal results, forfeits and downstream updates |
| `bracket.py` | Double-elimination bracket generation and implemented progression |
| `forfeits.py` | Lateness and technical-pause rule events |
| `map_results.py` | Append-only map outcomes, series aggregation and safe replay handling |
| `scheduling.py` | Match scheduling, supplied ping CSV selection, rest and daily slot limits |
| `disputes.py` | Filing, review, decisions, persistence and dependency blocking |
| `penalties.py` | Penalty audit log, fines, warnings, late-roster and DQ state |
| `prize_distribution.py` | Placement awards, organisation/player split, TDS and payout orchestration |
| `reports.py` | CSV payout persistence and reporting helpers |

### Current-phase BR-01–BR-12 coverage

| Rule | Current-phase implementation |
| --- | --- |
| BR-01 Eligibility | Registration, minimum-age and roster checks, roster locking, substitute swaps, and automatic forfeits for under-strength teams are implemented. Tournament start is represented by roster locking. |
| BR-02 Seeding | Weighted scoring, snake groups, deterministic organisation conflict swaps, and input validation are implemented and tested. |
| BR-03 Group stage | BO2 result validation, one round-robin pairing per team pair, 3/1/0 scoring, 0–2 forfeits, tiebreakers, and placement classification are implemented and tested. |
| BR-04 Double elimination | Bracket generation/progression and the Grand Final map advantage are implemented. Official loser routes and downstream correction are not verified without the official bracket map. |
| BR-05 Forfeits | Lateness and technical-pause thresholds are connected to map/match results. An unattributed pause forfeit blocks later map entry pending an authorized team attribution. |
| BR-06 Penalties | Warnings/fines, late-roster deductions, cheating DQ state, payout prevention, and group-standings recalculation are implemented. Existing completed bracket results are not fully rebuilt after DQ. |
| BR-07 Scheduling | Supplied region/ping CSVs can select a server; rest and daily slot limits are enforced. No official input dataset, fairness metric, or full dependency/seed batch scheduler is included. |
| BR-08 Disputes | Filing/review/decision state, dependency blocking, and audited group-map replay before bracket generation are implemented. Bracket replay is blocked. |
| BR-09 Prizes | Placement awards, zero group-exit awards, and tied MVP bonus calculation are implemented. The 6% remainder is left unallocated; MVP ratings are caller-supplied and MVP payout persistence is not integrated into the final team statement. |
| BR-10 Team split | Organization cap, map-count selection, and substitute half-share at 30% participation are implemented. Ordering against BR-12 still needs clarification. |
| BR-11 Taxes | Decimal-based TDS/payout calculations keep gross taxable winnings separate from fines, schedule payouts 30 days after the final, and support dispute/anti-cheat holds. Tax threshold interpretation and organization tax treatment remain open. |
| BR-12 Precedence | Workflow status and key bracket/payout gates exist. Not every lower-level API is restricted to a single strict linear sequence. |

### Data handling and CLI

CSV files store team/player records and generated tournament state. Files are
created under `data/` by default; `CS084_DATA_DIR` allows isolated execution.
Existing team rows with no organisation field remain readable. The demo uses
fictional team/player data and a separate data directory; tests use temporary
CSV paths. Core persistence includes teams, players, penalties, payout rows,
seeds, groups, standings, matches, map attempts, brackets, schedules, and
disputes.

`main.py` exposes command groups for registration/eligibility, seeding/groups,
standings, matches/brackets, map events/disputes, scheduling, penalties,
payouts/reports, and workflow status. `python main.py --help` and subcommand
help parsing are covered by tests. The command interface is intended for
development and integration, not as evidence that all tournament operations
are finalized.

### Data flow

1. `main.py` validates CLI syntax and calls registration/eligibility functions.
2. Seed and group modules read teams and seed records, validate them, then
   persist their generated results.
3. Group and bracket results are written to match records and passed to
   standings or bracket progression code.
4. Penalties and disputes are persisted to CSV; their state affects match
   progression and payout holds.
5. Final placement/prize inputs flow through the payout orchestrator. Gross
   winnings, fines, distributable money, taxable player winnings, TDS and net
   payouts remain separate values.

### Algorithms and rule handling

- **BR-02 seeding:** `0.6 * rating_rank_points + 0.4 * qualifier_points`.
  Scores sort descending, then team ID. Four groups use the repeating snake
  pattern. Organisation keys are whitespace-normalized and case-insensitive.
  Conflict resolution explores deterministic swaps that reduce existing
  conflicts without adding a conflict in either affected group.
- **Group standings:** wins/draws/losses award 3/1/0. Tiebreakers use overall
  points, head-to-head points, head-to-head map difference, overall map
  difference, maps won, and seed. Team ID is a final deterministic fallback.
- **Grand Final:** the upper-bracket finalist starts with a one-map advantage.
  The match is represented as actual map wins; a lower-bracket finalist must
  win three maps. The legacy `GF2` row remains `not_required` for CSV/API
  compatibility.
- **Lateness and pauses:** lateness outcomes are `<15`: no forfeit, `15–29`:
  map-one forfeit, `30+`: series forfeit. The 15-minute outcome is recorded as
  map one's actual winner/forfeiting team. Pause time is accumulated by map;
  exceeding 10 minutes on one map or recording a fourth series pause marks a
  map forfeit. If the responsible team is not known, later map entry is blocked
  until the official attribution is recorded.
- **Map results and disputes:** current map results are derived from an
  append-only attempt ledger; superseded attempts remain auditable. Complete
  group BO2 and bracket series outcomes are assembled from map winners. An
  upheld group-map dispute supersedes the disputed map and all later maps, then
  requires real replay results before standings are updated. This is limited to
  before bracket generation; downstream bracket replay is rejected.
- **Payout:** fines reduce money available for distribution before player
  splitting. TDS uses gross player winnings so fines do not reduce the taxable
  base. Payout rows are upserted by team/player natural key to avoid duplicate
  rows when a payout command is repeated. The implementation applies TDS to
  the entire share when it is strictly above INR 10,000; whether only the
  excess should be taxed needs faculty confirmation.
- **Server selection:** CLI scheduling can load team regions (`team_id,region`)
  and pings (`region,server,ping_ms`) from user-supplied CSVs. The server with
  the lowest two-team average ping is selected; ties are broken by server name.
  The repository contains templates only, not invented measurements.

## Error handling

Invalid IDs, scores, timestamps, roster changes, percentages, and monetary
values raise clear `ValueError` or `KeyError` exceptions. File writes use
temporary files where the module supports atomic replacement. Multi-file
transaction behavior is limited; errors are raised rather than converted to
success-shaped results.

### Testing performed

The `tests/` suite uses pytest and temporary CSV paths for module tests. Tests
cover weighted seeding, organisation conflict swaps, roster rules, standings
and circular tiebreaks, bracket progression, exact lateness/pause thresholds,
map replay, disputes, penalty persistence, payout thresholds, holds, repeated
payout execution, and help parsing for every CLI subcommand. The isolated demo
runner provides a CLI-level synthetic tournament check.

The verified full run was **220 passed, 1 deprecation warning** in an isolated
project copy. The synthetic CLI runner completed and produced champion
`DEMO01` with a payout statement. See the [phase completion report](submission_readiness.md)
for the run details.

### Current phase limitations

The official loser-route bracket map, real ping/region inputs and timezone
fairness definition were not present in the repository. Third-place group
teams are classified as lower entrants but are not assigned to a lower-bracket
slot without the official route map. Group-map replay is supported only before
bracket generation; bracket replay and downstream route correction remain
blocked rather than simulated. A cheating disqualification recalculates group
standings and prevents payment, but does not rebuild already completed bracket
results. Unattributed pause forfeits require an official team attribution
before map progression.

The scheduler accepts supplied region/ping CSVs and enforces rest and slot
limits, but there is no automated batch scheduler that orders all matches by
bracket dependency and seed. Fairness across time zones also requires a
faculty-defined measure and team time-zone data. The placement percentages
leave 6% unallocated. Workflow checks gate bracket generation and payout, but
do not force every lower-level API through a single linear lifecycle because
live penalties and disputes can occur in earlier stages. Payout treatment of
the organization share and strict BR-12 order need confirmation. See
`decision_log.md`.

## B. Work remaining for future phases

### FUTURE DEVELOPMENT PLAN

1. Complete remaining rule behavior against approved assignment decisions and
   preserve a test for each boundary and integration path.
2. Obtain the official bracket map, then finalize entrant placement, loser
   routing, deterministic bracket reconstruction, and downstream updates.
3. Extend dispute and cheating-DQ handling to safely correct completed
   bracket matches and dependent outcomes.
4. Receive official region/ping/time-zone inputs and the fairness definition;
   complete dependency/seed-aware scheduling and fairness validation.
5. Finalize placement remainder, MVP payout persistence, organization/player
   settlement order, substitute allocation, TDS basis, and payout holds after
   faculty clarification.
6. Strengthen workflow enforcement across CLI and module APIs without
   blocking legitimate live-event updates.
7. Add integration and edge-case tests for finalized decisions and run
   regression tests against isolated data.
8. Record the final demonstration, verify deployment/submission instructions,
   confirm team ownership details, and prepare the final submission package.

These are planned future activities, not claims of completed current-phase
work.

## Module ownership

| Module/area | Owner |
| --- | --- |
| Registration and eligibility | **Confirm with team** |
| Seeding and groups | **Confirm with team** |
| Standings, matches and bracket | **Confirm with team** |
| Scheduling and disputes | **Confirm with team** |
| Penalties and payouts | **Confirm with team** |
| Documentation/demo | **Confirm with team** |

No ownership or contribution is attributed without confirmation.

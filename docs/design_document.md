# Design Document

## Project

**CS-084-PS-129 — Esports Tournament Bracket, Seeding and Prize Split Engine
with Penalties**

## Architecture

The application is a Python command-line program. `main.py` parses commands
and calls focused functions from `modules/`. Modules own tournament rules;
`config.py` provides paths to CSV persistence. The program has no web server,
database server, or graphical interface.

## Module responsibilities

| Module | Responsibility |
| --- | --- |
| `registration.py` | Team/player CSV registration and lookup |
| `eligibility.py` | Age, roster, roster-lock and substitute-swap validation |
| `seeding.py` | Manual, ranking, performance and weighted seeds |
| `groups.py` | Snake draft, organisation conflict resolution and pairings |
| `standings.py` | Group results, points, tiebreakers and qualifiers |
| `matches.py` | Match records, normal results, forfeits and downstream updates |
| `bracket.py` | Double-elimination bracket generation and progression |
| `forfeits.py` | Lateness and technical-pause rule events |
| `map_results.py` | Append-only map outcomes, series aggregation and safe replay handling |
| `scheduling.py` | Match scheduling, timezone conversion, rest and daily slot limits |
| `disputes.py` | Filing, review, decisions, persistence and dependency blocking |
| `penalties.py` | Penalty audit log, fines, warnings, late-roster and DQ state |
| `prize_distribution.py` | Placement awards, organisation/player split, TDS and payout orchestration |
| `reports.py` | CSV payout persistence and reporting helpers |

## Data flow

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

## Algorithms and rule handling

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
  rows when a payout command is repeated.

## CSV storage

Files are stored under `data/` using paths from `config.py`. Core files include
teams, players, penalties, player payouts, team payout summaries, seeds, groups,
standings, matches, map-result history, brackets, disputes, schedules, and
match-rule events.
Generated files use headers and UTF-8. Existing team rows without the optional
`organisation` column are still readable.

Tests should patch CSV paths to temporary directories. Production CSVs are
input/state, not fixtures, and should not be cleaned as part of tests.

## Error handling

Invalid IDs, scores, timestamps, roster changes, percentages, and monetary
values raise clear `ValueError` or `KeyError` exceptions. File writes use
temporary files where the module supports atomic replacement. Multi-file
transaction behavior is limited; errors are raised rather than converted to
success-shaped results.

## Testing approach

The `tests/` suite uses pytest and temporary CSV paths for module tests. Tests
cover weighted seeding, organisation conflict swaps, roster rules, standings
and circular tiebreaks, bracket progression, exact lateness/pause thresholds,
disputes, penalty persistence, payout thresholds, holds and repeated payout
execution.

## Known limits

The official loser-route bracket map, ping/region inputs and timezone fairness
definition were not present in the repository. Group-map replay is supported
only before bracket generation; bracket replay and downstream route correction
remain blocked rather than simulated. Unattributed pause forfeits also require
an official team attribution before map progression. The placement percentages
leave 6% unallocated. These limits are recorded in `decision_log.md`.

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

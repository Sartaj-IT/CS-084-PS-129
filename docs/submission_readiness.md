# Current Phase Completion Summary and Future Development Plan

## Scope and evidence

This project is being completed in phases. The objective of the current phase
is to deliver and document a modular Python CLI prototype, implement and test
selected behavior across BR-01–BR-12, and provide isolated sample data and
demonstration material. This report does not claim that the complete
tournament-management system or all assignment requirements are finished.

The assessment uses requirements supplied in the project conversation; no
separate assignment-email file was present in the repository. Statuses
describe code verified in this phase, not just test existence. **COMPLETE**
means the listed behavior is implemented for the phase; **PARTIAL** means a
working subset exists but further rules, integration, or official inputs
remain.

## A. WORK COMPLETED IN THE CURRENT PHASE

### Phase completion summary

- Modular Python 3.10+ command-line prototype with CSV-backed persistence.
- Registration/eligibility, seeding/group allocation, standings, match and
  bracket operations, forfeits, map/dispute records, penalties, scheduling
  inputs, prize splitting, TDS, payout reporting, and workflow status modules.
- CLI commands for implemented operations, including isolated data-path
  support through `CS084_DATA_DIR`.
- Fictional 16-team/80-player sample data and a runner that executes a
  representative tournament path without writing to the normal `data\`
  directory.
- Updated README, design document, decision log, demo script, and this phase
  report. The design PDF is generated from the current design document.

## Requirement compliance

| Requirement | Expected behaviour | Implementation evidence | Test evidence | Current-phase status and explanation |
| --- | --- | --- | --- | --- |
| BR-01 Eligibility | Age limits; one team per player; 5 main players and up to 2 substitutes; roster lock; 24-hour notice and 2-swap limit; under-strength forfeits | `modules/registration.py`, `modules/eligibility.py`, `modules/matches.py` | `tests/test_registration.py`, `tests/test_eligibility.py`, `tests/test_matches.py` | **PARTIAL** — Core roster checks and match forfeiture are implemented. The tournament-start condition is represented by roster locking rather than a separate tournament-start event. |
| BR-02 Seeding | Weighted score, 16 teams in four snake-draft groups, deterministic organisation conflict swaps | `modules/seeding.py`, `modules/groups.py` | `tests/test_seeding.py`, `tests/test_groups.py` | **COMPLETE** — Deterministic seeding, conflict resolution, and invalid/duplicate input cases are covered. |
| BR-03 Group stage | BO2 single round robin, points, forfeit score, full tiebreakers and rank progression | `modules/standings.py`, `modules/groups.py`, `modules/matches.py` | `tests/test_standings.py`, `tests/test_groups.py`, `tests/test_matches.py` | **COMPLETE** — BO2 validation, one pairing per team pair, 0–2 forfeits, circular-tie tiebreaking, complete-round-robin gating, and top-two/third/fourth progression are tested. |
| BR-04 Double elimination | 8 upper/4 lower entrants, match formats, Grand Final advantage, official loser routes, reproducibility | `modules/bracket.py`, `modules/matches.py` | `tests/test_bracket.py` | **PARTIAL** — Bracket progression and the one-map Grand Final advantage are tested. The official loser-route map is absent; third-place lower entrants cannot be authoritatively routed, and completed bracket routes cannot safely be rebuilt after a DQ or replay. |
| BR-05 Forfeits | 15/30-minute lateness thresholds; 10-minute map and 3-pause series limits | `modules/forfeits.py`, `modules/map_results.py`, `modules/matches.py` | `tests/test_forfeits.py`, `tests/test_map_results.py` | **PARTIAL** — Exact thresholds and map-level outcomes are represented. An over-limit pause with no identified offending team is intentionally unresolved and blocks progression until an authorized attribution is supplied. |
| BR-06 Penalties | Warning then fine; cheating DQ, voided results and opponent wins; late-roster deduction; fines before split | `modules/penalties.py`, `modules/matches.py`, `modules/standings.py`, `modules/prize_distribution.py` | `tests/test_penalties.py`, `tests/test_prizes.py`, `tests/test_matches.py` | **PARTIAL** — Penalties are persisted and DQ prevents a prize; group standings can be recalculated. Already completed bracket outcomes are not rebuilt because official downstream routes are unavailable. |
| BR-07 Scheduling | Region/ping server choice; rest and daily caps; dependency/seed order; timezone fairness | `modules/scheduling.py`, `main.py` | `tests/test_scheduling.py` | **PARTIAL** — Supplied region/ping CSVs drive server selection, and rest/daily limits are enforced. No official region/ping dataset, timezone data or fairness metric is supplied; there is no complete dependency/seed batch scheduler. |
| BR-08 Disputes | 30-minute filing; admin decision; block dependencies; upheld map replay from prior score | `modules/disputes.py`, `modules/map_results.py`, `modules/matches.py` | `tests/test_disputes.py`, `tests/test_map_results.py` | **PARTIAL** — Filing, review, hold/block behavior and audited group-map replay are supported before bracket generation. Bracket replay is blocked rather than simulating unknown downstream route corrections. |
| BR-09 Prizes | Placement awards, 6% remains unallocated, group exits get zero, MVP bonus and equal tie split | `modules/prize_distribution.py`, `modules/reports.py`, `main.py` | `tests/test_prizes.py` | **PARTIAL** — Placement calculations leave the 6% unallocated and tied MVP ratings split evenly. MVP ratings are caller-supplied; MVP payout persistence and integration into the final team payout statement are not defined. |
| BR-10 Team split | Organization cap 20%; top five by maps; eligible substitute half-share from player pool | `modules/prize_distribution.py` | `tests/test_prizes.py` | **PARTIAL** — The cap, map ranking and exact 30% substitute threshold are tested. BR-12 conflicts with the described organization/substitute processing order; the code follows the documented net-team-amount then organization-share calculation pending clarification. |
| BR-11 Taxes | 30% TDS, threshold, fines excluded from taxable base, rupee rounding, 30-day schedule and holds | `modules/prize_distribution.py`, `modules/reports.py` | `tests/test_prizes.py` | **PARTIAL** — Gross winnings remain the taxable base, fines remain separate, payouts are rounded/scheduled, and open dispute/anti-cheat holds are checked. Whole-share versus excess-only taxation and organization TDS treatment need confirmation. |
| BR-12 Precedence | Enforce eligibility → seeding → groups → bracket → forfeits/penalties → disputes → placement → split → organization/substitutes → TDS | `modules/workflow.py`, `modules/bracket.py`, `modules/prize_distribution.py`, `main.py` | `tests/test_workflow.py`, `tests/test_bracket.py`, `tests/test_prizes.py` | **PARTIAL** — Workflow status and key bracket/payout gates exist. Lower-level APIs are not all forced through one strict lifecycle; live penalties and disputes also occur during earlier stages. |

## Test coverage and validation

- Full suite: **220 passed, 1 warning**, run as
  `python -m pytest -v` in an isolated project copy.
- Warning: the installed AnyIO pytest plugin imports pytest's deprecated
  `CallSpec2` alias. It is an environment/dependency warning, not a test
  failure.
- The run includes CLI help parsing tests for subcommands.
- The synthetic CLI workflow completed with champion `DEMO01` and produced a
  final payout statement in its isolated data directory. This is sample output,
  not an official tournament result.
- `python main.py --help` succeeded.
- The standard-library PDF builder generated and structurally validated
  `docs/design_document.pdf`.
- `git diff --check` passed.
- SHA-256 comparisons confirmed that the repository's existing `data\` CSVs
  were unchanged. The demo and full test suite ran using temporary or copied
  data.
- The suite covers seeding conflicts and reproducibility, eligibility and
  roster constraints, group circular ties, bracket progression, exact
  forfeit/pause thresholds, dispute replay, payout thresholds/fines/holds,
  substitute participation, repeated payout execution, scheduling inputs and
  CLI integration.

## Deliverables checklist

- [x] Modular Python project and CSV persistence.
- [x] README and design document source.
- [x] Design document PDF generated and structurally validated.
- [x] Decision log records assumptions and unresolved decisions.
- [x] Five-minute demonstration script.
- [x] Fictional 16-team sample data and isolated end-to-end CLI runner.
- [x] Full test suite passes in an isolated project copy.
- [x] Current-phase demo execution and output documented.
- [ ] Recording/uploading the final demonstration video is planned for
  submission preparation; no video link is claimed yet.

## B. WORK REMAINING FOR FUTURE PHASES

### FUTURE DEVELOPMENT PLAN

1. Complete remaining tournament rules against approved requirements and
   extend direct tests for boundary conditions and integrations.
2. Obtain and apply the official bracket map to finalize entrant placement,
   loser routing, reproducible progression, and safe downstream correction.
3. Improve dispute replay and cheating-DQ handling for completed bracket
   matches without fabricating routes or results.
4. Obtain official region, ping, and team time-zone inputs plus a fairness
   definition; complete dependency/seed-aware scheduling.
5. Finalize prize distribution, the unallocated pool, organization shares,
   substitute allocation, MVP persistence, and TDS/fine settlement.
6. Strengthen workflow enforcement across CLI and module APIs while allowing
   legitimate live-event updates.
7. Expand end-to-end integration, edge-case, and regression testing using
   isolated data; verify payout idempotency and CSV integrity.
8. Complete final demo recording, deployment/submission preparation, and
   confirmation of team contribution details.

### Faculty clarifications and supplied inputs for later phases

1. **Prize allocation:** placement awards total 94%; confirm whether the
   remaining 6% remains unallocated or provide an authorized allocation.
2. **Official bracket map:** provide the precise upper/lower loser routes and
   the intended placement of the four group third-place teams.
3. **Bracket DQ/replay recovery:** specify how downstream bracket matches and
   loser routes change after a cheating DQ or upheld bracket-map dispute.
4. **TDS threshold basis:** confirm whether 30% applies to the whole share
   after a winner exceeds INR 10,000, or only to the excess over INR 10,000.
5. **Organization tax settlement:** confirm whether the organization's
   contracted share is subject to TDS and how tax is reconciled with player
   settlements and team fines.
6. **BR-12 ordering:** reconcile the stated order of player split, organization
   share and substitute allocation with BR-10's wording.
7. **Scheduling fairness:** supply official team regions and ping values,
   team time zones, a timezone fairness measure, and whether batch scheduling
   must automatically order by bracket dependency then seed.
8. **MVP source:** specify the authoritative source and persistence format for
   playoff ratings, and whether the MVP bonus is part of the final payout
   statement.
9. **Team submission details:** confirm actual module ownership/contribution
   and provide the recorded demo-video URL during final submission preparation.

## Phase assessment

The current phase has a documented, tested implementation and reproducible
sample demonstration. The overall project remains in progress by design.
Items in section B are future-phase work and must not be presented as complete
or fully compliant until implemented and verified.

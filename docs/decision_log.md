# Decision Log

This log records choices and unresolved inputs for the **current project
phase**. Implemented behavior is not a claim that the full tournament system
is complete. Future development is described after the open decisions.

## A. Current-phase implemented decisions

| Decision | Reason |
| --- | --- |
| Weighted seeding ties sort by team ID | The assignment requires reproducibility but specifies no score tie-break. |
| Organisation matching ignores case and repeated whitespace | Equivalent organization spellings should not create separate group identities. |
| Blank legacy organisation values are treated as unknown | Existing CSV rows predate the optional organisation field. |
| Player map-count ties sort by player ID | Deterministic output is required; the assignment gives no tie rule. |
| A locked roster is treated as tournament-start state for automatic forfeiture | The existing model has a roster lock but no separate tournament-start event. |
| Repeated late-roster payout execution reuses the recorded deduction | One late-roster penalty should not be charged again when a payout command is retried. |
| Payout persistence uses a team/player natural key | A team has one tournament payout statement per player; retries update records rather than append duplicates. |
| `GF2` is kept as a `not_required` compatibility row | The assignment specifies a one-map Grand Final advantage, not a reset final; retaining the row avoids removing the existing CSV shape. |
| Demo roster and names are fictional | The synthetic dataset validates the workflow without changing official team details or implying real participants. |
| `CS084_DATA_DIR` is an explicit opt-in runtime path override | The default remains the existing project `data/` directory; isolated demos/tests can use a separate directory without copying over user state. |
| Team-region and ping CSVs are caller-supplied inputs | The CLI can select a lowest-average-ping server without embedding invented regions or measurements. |

## Open decisions for later phases

1. **Unallocated prize pool:** BR-09 placements total 94%. Confirm whether the
   remaining 6% is intentionally unallocated or provide an authorized rule.
   The implementation leaves it unallocated.
2. **Payout order:** BR-10 describes deducting the organisation share before
   splitting the player pool; BR-12 lists prize split before organisation share
   and substitutes. Current calculation takes the contracted organisation
   amount from the net team prize, then splits the remainder with substitute
   weights. Confirm the intended order if BR-12 is meant to change that.
3. **Official bracket map:** provide the prescribed upper/lower loser routes.
   Existing generated routes are not verified against an external map.
4. **Server selection:** provide team regions and a ping table. No ping values
   are fabricated. The CLI input headers are `team_id,region` and
   `region,server,ping_ms`; the template CSVs intentionally contain headers
   only.
5. **Timezone fairness:** define the fairness metric (for example local start
   time limits or equalized UTC offsets) and the official team time zones.
6. **Bracket map replay:** group-stage map disputes can be replayed before
   bracket generation using the persisted map-attempt ledger. Specify how an
   upheld bracket-map dispute should revise downstream winners, losers and
   routes; that replay is currently blocked rather than simulated.
7. **Pause attribution:** a pause beyond the limit requires an identified
   forfeiting team to record a winner. If it is unknown at the time, the map
   ledger blocks progression until an official attribution is recorded.
8. **Tax settlement:** confirm whether the organisation's contracted share is
   itself subject to TDS and how TDS/fines are reconciled between gross team
   awards and player/organisation settlements. The current implementation
   taxes gross player shares and does not subtract fines from the taxable base.
9. **TDS threshold basis:** confirm whether, once a winner's share exceeds
    INR 10,000, TDS applies to the whole share or only the amount above INR
    10,000. The current calculation taxes the whole share only when it is
    strictly above the threshold.
10. **MVP source:** confirm the upstream source/shape for playoff-only ratings.
   The MVP helper assumes callers pass playoff ratings.
11. **Substitute replacement history:** confirm whether removed substitute
    records must remain in a historical roster log. Current roster CSV records
    represent active players.
12. **Workflow precedence:** confirm how BR-12 should be enforced where it
    conflicts with real-time events (forfeits, penalties, and disputes can
    occur during earlier stages). Current gates check completed groups, bracket
    completion, open disputes and disqualification before payout; they do not
    lock every API into one strictly linear sequence.
13. **Team ownership:** confirm module owners and contributions before
    submission. The design document intentionally uses confirmation markers.
14. **Demo video:** add the actual recording link after the team records and
    uploads its 5-minute demonstration.

## FUTURE DEVELOPMENT PLAN

Later phases should proceed in this order:

1. Obtain the official bracket map and faculty decisions listed above.
2. Complete bracket routing and safe correction after disputes or
    disqualification.
3. Finalize scheduling inputs and fairness policy, then implement the agreed
    end-to-end scheduler behavior.
4. Finalize prize, organisation-share and TDS decisions, then integrate MVP
    and winner payouts consistently.
5. Strengthen stage gates, complete integration and edge-case regression
    testing, and verify data isolation.
6. Record the final five-minute demonstration and prepare submission materials
    using confirmed team contribution details.

No future-phase behavior is implied to be complete by this roadmap.

# Five-Minute Demo Script

This script describes a live demonstration of the current CLI. Run commands
from the repository root. Use a clean copy of the project or unique `DEMO`
IDs; do not overwrite tournament CSV data. The commands below are examples,
not captured output.

## 0:00–0:40 — Project and CLI

```powershell
python main.py --help
python main.py list-teams
```

Explain the modular CLI and CSV persistence.

## 0:40–1:30 — Registration and BR-01

```powershell
python main.py register-team DEMO1 "Demo Falcons" --sport Esports --city Pune --organisation "North Esports"
python main.py register-player DEMO1P1 "Player One" DEMO1 20 --role main
python main.py check-team DEMO1
```

Explain age and roster checks. In a prepared demo dataset, register the
remaining four main players before showing a successful five-player check.

## 1:30–2:10 — Weighted seeding and snake allocation

With a prepared 16-team dataset, seed using corresponding IDs:

```powershell
python main.py seed-weighted --ratings "DEMO1=90,DEMO2=80" --qualifier-points "DEMO1=70,DEMO2=100"
python main.py generate-groups --group-size 4 --num-groups 4
python main.py list-groups
```

Explain the 60/40 score and deterministic organisation conflict swaps. For a
full four-group demonstration, prepare all 16 teams and matching score entries
before recording.

## 2:10–3:10 — Match and bracket progression

Use the prepared bracket's ready match IDs:

```powershell
python main.py show-bracket
python main.py advance-bracket UB-R1-M1 TEAM_ID --score-a 2 --score-b 1
```

Explain upper/lower progression and the upper finalist's one-map advantage in
the Grand Final. The exact loser routes should be compared with the official
assignment map when provided.

## 3:10–4:00 — Map outcomes and upheld dispute replay

For a prepared scheduled group match:

```powershell
python main.py record-map-result MATCH_ID 1 TEAM_A
python main.py record-map-result MATCH_ID 2 TEAM_B
python main.py create-dispute MATCH_ID TEAM_A "Review map one" --map-number 1
python main.py review-dispute DISPUTE_ID
python main.py uphold-dispute DISPUTE_ID ADMIN
python main.py record-map-result MATCH_ID 1 TEAM_B --source replay
python main.py record-map-result MATCH_ID 2 TEAM_B --source replay
```

Explain the 30-minute filing deadline, append-only attempt history and that
the replay's real map results—not a fabricated correction—recalculate group
standings. Bracket-stage replay is deliberately blocked because downstream
routes cannot safely be recomputed without the official bracket map.

## 4:00–4:40 — Forfeits and scheduling

For a prepared scheduled match:

```powershell
python main.py record-lateness MATCH_ID TEAM_ID 15
python main.py record-pause OTHER_MATCH_ID 1 11 --forfeiting-team TEAM_ID
python main.py schedule-match MATCH_ID 2026-12-15 10:00 --timezone Asia/Kolkata
```

Explain the exact 15/30-minute and 10-minute thresholds, 60-minute rest rule
and daily 8-series limit. Point out that an official region/ping table is not
present in the repository.

## 4:40–5:00 — Payout and close

Use a prepared winning team's five-player map data:

```powershell
python main.py payout TEAM_ID 200000 15 --final-date 2026-12-10 --player-maps "P1=30,P2=25,P3=20,P4=15,P5=10" --team-map-total 100 --substitute-ids "P5"
```

Explain the organisation cap, substitute weighting, gross-based TDS, fine
deduction and payout hold. State that 6% of the listed placement pool remains
unallocated pending assignment clarification.

## Video link

**Actual demo video:** `[Add the team's uploaded video URL here]`

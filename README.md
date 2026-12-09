# Sports Tournament Management System

A modular Python console application for registering teams and players, checking eligibility,
applying penalties, distributing prizes, and generating reports.

## Project structure

- `main.py`: command-line interface
- `config.py`: file and directory configuration
- `modules/`: tournament feature modules
- `data/`: CSV data storage
- `tests/`: unit tests

## Setup

```powershell
cd CS-084-PS-129
python -m pip install pytest
```

## Run

```powershell
python main.py list-teams
python main.py register-team T001 Falcons --sport Cricket --city Pune
python main.py register-player P001 Aarav T001 22
python main.py check-team T001
python main.py penalty T001 5 --reason "Late arrival"
python main.py prizes 100000
python main.py summary
python main.py team-report T001
```

BR-01 registration and eligibility examples:

```powershell
python main.py register-team T001 Falcons --sport Esports --city Pune
python main.py register-player P001 Aarav T001 20 --role main
python main.py register-player P002 Riya T001 17 --role substitute
python main.py check-team T001
python main.py check-team T001 --lan
python main.py lock-roster T001
```

Finance and penalty examples:

```powershell
python main.py toxic T001
python main.py disqualify-cheating T001
python main.py tds 10001
python main.py split-prize 200000 20
python main.py prizes 5000000
python main.py payout T001 200000 20 --final-date 2026-12-31 --player-maps "P1=30,P2=25,P3=20,P4=15,P5=10" --substitute-ids "P5"
```

The central payout command follows this order:

1. Check cheating disqualification.
2. Apply late-roster penalty when requested.
3. Separate gross winnings and fines.
4. Deduct fines from distributable prize money.
5. Apply organisation share and player splits.
6. Calculate TDS and create payout statements.
7. Schedule payouts or hold them for disputes/reviews.

Payout records are appended to:

- `data/team_penalties.csv`
- `data/player_payouts.csv`
- `data/team_payout_summaries.csv`

The prize module implements:

- BR-09 place percentages for places 1 through 8
- BR-10 organisation and player-pool splitting
- 30% TDS for each payout above ₹10,000
- MVP tie splitting
- 30-day payout scheduling and dispute/anti-cheat holds

- General tournament players must be at least 16.
- Final-LAN players must be at least 18.
- Teams require 5 eligible main players and may have at most 2 substitutes.
- A player ID can be associated with only one team.
- Calling `lock-roster` prevents substitute swaps; the CLI does not invent a tournament start time.

## Test

```powershell
python -m pytest -q
```

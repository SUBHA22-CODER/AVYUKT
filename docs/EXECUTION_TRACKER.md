# Execution tracker

States: `NOT_STARTED`, `IN_PROGRESS`, `BLOCKED`, `IMPLEMENTED`, `TESTED` (on a laptop), `HARDWARE_VERIFIED`. Started 2026-12-24.

## Done in this session

| Task | Status | Files | Tests and outcome | Remaining | Next |
|---|---|---|---|---|---|
| Baseline | TESTED | `EXECUTION_BASELINE.md` | 540 Python, 29 JavaScript passed | Board not read | Owner runs the read-only audit |
| Sensor message and decoder | TESTED | `mcu_sensors.py`, `sensors.py` | 39 tests, including the BMP280 datasheet's example | Real sensors | Scanner |
| Sensor sketch, scanner copy | IMPLEMENTED | `mcu/` | Compiled for the laptop against a pretend bus, 5 tests | **Not compiled for the board** | ⚠ approval |
| Board app builder | TESTED | `make_sensor_app.py` | 2 tests | Real Bridge | ⚠ approval |
| BH1750 in backend and dashboard | TESTED | `schemas.py`, `console*.js`, `node.py` | Browser test on SQLite | PostgreSQL run | Start the test database |
| Glare reported as fog | TESTED | `haze.py` | 22 new tests. False `SEVERE` 20 → 5 of 80 drawn pictures; evaluation otherwise unchanged | In real fog with a large glow, `SEVERE` 29 → 16 of 30, the rest `UNKNOWN` | Owner confirms the trade; real footage |
| Known faults in packages | TESTED | `check_dependencies.py` | 0 in packages AVYUKT uses | `pip`, `setuptools` are old | ⚠ approval to update |

## Final checks on 2026-12-24, laptop, simulated input

| Check | Passed | Failed | Skipped |
|---|---|---|---|
| Python | 613 | 0 | **192: PostgreSQL, container not started** |
| JavaScript | 30 | 0 | 0 |
| Browser, SQLite | 38 | 0 | 0 |
| Demo, motorcycle demo, integration ride | 8, 8, 15 | 0 | 0 |

One mobile demo run failed with `401`, because two demos were started on one port. Run again on its own port, it passed.

## Acceptance list

| # | Requirement | Status |
|---|---|---|
| 1 | Software modules / hardware connections | TESTED / BLOCKED |
| 2 | Unfinished implementation | IN_PROGRESS |
| 3 | Real BMP280 and BH1750 readings | BLOCKED: needs flashing approval |
| 4 | Phone camera stream | BLOCKED: needs the phone |
| 5 | Microcontroller to Linux | HARDWARE_VERIFIED for the LED test only (2026-12-23), not for sensors |
| 6 | Edge to backend | TESTED |
| 7 | Database | TESTED, PostgreSQL last on `3fdbfab` |
| 8 | Relevance and rider warning | TESTED |
| 9 | Dashboard with actual data | BLOCKED: only simulated data exists |
| 10 | End-to-end demonstration | TESTED as simulation; BLOCKED with hardware |
| 11 | Faults fixed and tests repeated | TESTED |
| 12 | Final validation report | NOT_STARTED: needs 3, 4, 9 and 10 |

**AVYUKT is not complete.** The chain from phone camera through the UNO Q to a rider has never run on hardware.

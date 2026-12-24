# Phase 7: Validation report

**Date:** 2026-12-24. **Where:** one Windows laptop. All hazards, videos, positions and nodes were made up.

**Status: every check has a verified result and passed.** The last one, the 30-minute memory run, was completed on 2026-12-24 after the rest of this report was written. The owner decides whether Phase 7 is accepted.

> **AVYUKT is not road-ready.** These results show that the software behaves as designed on a laptop. They do not show that it finds hazards on real roads, runs on the UNO Q, or warns a rider on a real phone.

Details: [security audit](PHASE_7_SECURITY_AUDIT.md), [performance report](PHASE_7_PERFORMANCE_REPORT.md).

## Final test runs

| What | Command (from the project folder) | Passed | Failed | Skipped |
|---|---|---|---|---|
| Python, both databases | `.venv\Scripts\python -m pytest`, run in six parts, with `AVYUKT_REQUIRE_POSTGRES=1` | 732 | 0 | 0 |
| JavaScript | `node --test backend/tests/rider-logic.test.mjs backend/tests/rider-map.test.mjs backend/tests/console-logic.test.mjs` | 29 | 0 | 0 |
| Browser, SQLite | `.venv\Scripts\python scripts/run_browser_tests.py` | 38 | 0 | 0 |
| Browser, PostgreSQL | the same with `--database …` | 38 | 0 | 0 |
| Demo, SQLite and PostgreSQL | `scripts/run_demo.py`, and with `--database …` | 8 + 8 | 0 | 0 |
| Motorcycle demo, both | `scripts/run_mobile_demo.py`, and with `--database …` | 8 + 8 | 0 | 0 |
| Integration ride, both | `scripts/run_integration.py`, and with `--database …` | 15 + 15 | 0 | 0 |
| Docker, AVYUKT only | `scripts/check_compose.py --part setup` and `--part outages` | 11 + 8 | 0 | 0 |
| Code check | `.venv\Scripts\ruff check .` | clean | | |
| Secret scan | `.venv\Scripts\python scripts/check_secrets.py` | 0 problems | | |
| Memory, 30 minutes (later, on `03b0422`) | `scripts/measure_memory.py --minutes 30` | 1 | 0 | |

`--database …` is `--database postgresql://test:test@127.0.0.1:55432/test`, the throwaway database from `compose.test.yml`.

**Formatting:** the project has no automatic formatter. `ruff format` would rewrite 74 files, so it was not applied.

> **Later changes:** newer results, after the sensor and glare work, are in [EXECUTION_TRACKER.md](EXECUTION_TRACKER.md).

## Failures on the way

| Failure | Cause | What was done |
|---|---|---|
| Integration ride on PostgreSQL, 14 of 15 | The check wanted 8 seconds between discovery and delivery. On the slowed laptop the vehicle was found later, so it was about 7. The event itself kept its exact time | The outage is now counted from the discovery. Passed on both databases |
| Memory run stopped twice, after 3.5 and 20.2 of 30 minutes | The **laptop's** memory passed the 90 % limit (91.2 % and 90.8 %). AVYUKT itself used about 150 MB of 16.9 GB. Small tests run at the same time may have added to it | Limit kept. Not tried a third time, because memory was still short |
| New security tests | They showed the faults F1 to F8 | Fixed, see the audit |

## Reliability

| Asked for | Evidence |
|---|---|
| SQLite and PostgreSQL behave alike | All storage and API tests run on both |
| Offline delivery and recovery | `tests/test_delivery.py`, integration ride, Docker outages |
| Copies and expiry | Delivery tests, `test_replay_cannot_bring_back_…` |
| GPS loss and recovery | `edge/tests/test_location.py`, integration ride |
| Wrong clocks and dates | Delivery tests, extreme dates in `test_security.py` |
| Backend failure and recovery | Backend and database killed, frozen and restarted |
| Damaged queue | File damage (existing) and a single damaged row (new) |
| Node health, revoked keys | Page and security tests |
| Old data on both pages | Browser tests |

## Criteria of the project plan

| Criterion | Result |
|---|---|
| 7.1 All tests pass, no unexplained skips | Met |
| 7.2 Figures name device, input, version, runs, median and P95 | Met |
| 7.3 Titled "Laptop", not used for the UNO Q | Met |
| 7.4 Memory grows less than 20 MB in 30 minutes | Met on the laptop: backend -9.3 MB, camera program -11.9 MB. Limits of the measurement are in the [performance report](PHASE_7_PERFORMANCE_REPORT.md) |
| 7.5 Observation to rider: P95 at most 5 s | Met on the laptop, added up from two parts: observation to server answer 0 to 0.5 s in the demos, report to announcement at most 2.2 s in the browser |
| 7.6 Missed events and false alarms listed with a cause | **Not repeated in this phase.** The detection program did not change; drawn rides are analysed in [VISION_EVALUATION.md](VISION_EVALUATION.md). No real clips exist |

## Not tested

- Real roads, camera, phone, GPS, voice, vibration, mobile network or UNO Q.
- More than 8 callers at once, or running for days.
- The GitHub checks have never run on GitHub.
- An independent security review: author and tester are the same.

## Before hardware integration

1. ~~A completed 30-minute memory run.~~ Done later the same day.
2. **Power arrangement for the UNO Q**, still undecided.
3. **Real road footage**, to learn whether hazards are found at all.
4. **HTTPS**, before any phone or node uses a network that others share (O1).
5. ~~A check of the packages for known faults (O5).~~ Done later the same day.
6. Owner's confirmation that hazards of a revoked node stay unless the operator withdraws them (F8, O3).

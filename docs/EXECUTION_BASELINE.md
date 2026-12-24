# Execution baseline

- **Date:** 2026-12-24. **Branch:** `feature/avyukt-product` at `3001b9d`, clean, nothing pushed.
- Written from the repository, its reports and new test runs. **The board was not read today**: SSH asks for a password.

## 1. Architecture

Phone camera → edge program → event queue on disk → FastAPI backend → SQLite or PostgreSQL/PostGIS → rider page and dashboard. Diagrams, data flow, failure paths and responsibilities are in [SYSTEM_ARCHITECTURE.md](./SYSTEM_ARCHITECTURE.md), which serves as the final architecture document.

## 2 and 3. Phases

| Phase | State |
|---|---|
| 0, 1, 3, 4, 5, 6 | Done on a laptop. Phone parts of 6 are untested |
| 2 Vision | Built. **Incomplete:** no real road footage |
| 7 Validation | **Incomplete:** the 30-minute memory run was stopped at 20.2 minutes |
| 8 UNO Q preparation | Started here with the sensor path |
| 9 Final review | Not started |

## 4. Known faults at the start

- Headlight glare in clear weather was reported as severe fog. Found and reduced today, see the tracker.
- No program for the microcontroller existed, and BH1750 was missing entirely.
- Open security points O1 to O11 in the [audit](./PHASE_7_SECURITY_AUDIT.md).

## 5. Tests at the start

540 Python and 29 JavaScript tests passed. 192 were skipped, because the PostgreSQL test container was not started.

## 6. Hardware

| Part | State | Evidence |
|---|---|---|
| UNO Q, LED3 and Bridge | **Hardware-tested 2026-12-23** | 1,000 of 1,000 calls correct, median 7.1 ms; the owner saw the LED |
| Edge program on the UNO Q | **Blocked** | The first test was stopped because of the power supply |
| BMP280 | Reported as wired, not verified | |
| BH1750 | Perhaps wired, not verified | |
| Phone camera, phone GPS | Not tested | |

## 7. Microcontroller firmware

**Unknown today.** On 2026-12-23 it held the LED test, read back and compared, on unchanged base firmware from board package 1.1.0. The backup is partial, see [MCU_INTEGRATION.md](./MCU_INTEGRATION.md).

## 8. Backend and pages

Implemented and tested on a laptop with both databases. Plain HTTP only.

## 9. Main risks

1. Nobody knows how well hazards are found on real roads.
2. The board has not yet run the edge program for any length of time.
3. No HTTPS, so phones cannot use GPS except through `localhost`.

## 10. Remaining work

See [EXECUTION_TRACKER.md](./EXECUTION_TRACKER.md).

## Where the requested documents are

| Asked for | File |
|---|---|
| FINAL_ARCHITECTURE | [SYSTEM_ARCHITECTURE.md](./SYSTEM_ARCHITECTURE.md) |
| HARDWARE_SETUP | [HARDWARE.md](./HARDWARE.md) |
| API_REFERENCE | [API.md](./API.md) |
| VALIDATION_REPORT | [PHASE_7_VALIDATION_REPORT.md](./PHASE_7_VALIDATION_REPORT.md) |
| SECURITY_REVIEW | [PHASE_7_SECURITY_AUDIT.md](./PHASE_7_SECURITY_AUDIT.md) |
| KNOWN_LIMITATIONS | [SAFETY_AND_LIMITATIONS.md](./SAFETY_AND_LIMITATIONS.md) |

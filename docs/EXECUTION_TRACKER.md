# Execution tracker

States: `NOT_STARTED`, `IN_PROGRESS`, `BLOCKED`, `IMPLEMENTED`, `TESTED` (on a laptop), `HARDWARE_VERIFIED`. Started 2026-12-24.

## Done in this session

| Task | Status | Files | Tests and outcome | Remaining | Next |
|---|---|---|---|---|---|
| Baseline | TESTED | `EXECUTION_BASELINE.md` | 540 Python, 29 JavaScript passed | Board not read | Owner runs the read-only audit |
| Sensor message and decoder | TESTED | `mcu_sensors.py`, `sensors.py` | 39 tests, including the BMP280 datasheet's example | Real sensors | Scanner |
| Sensor sketch, scanner copy | IMPLEMENTED | `mcu/` | Compiled for the laptop against a pretend bus, 5 tests | **Not compiled for the board** | ⚠ approval |
| Board app builder | TESTED | `make_sensor_app.py` | 2 tests | Real Bridge | ⚠ approval |
| BH1750 in backend and dashboard | TESTED | `schemas.py`, `console*.js`, `node.py` | Browser tests on SQLite and PostgreSQL | Real sensor | Scanner |
| Glare reported as fog | TESTED | `haze.py` | 22 new tests. False `SEVERE` 20 → 5 of 80 drawn pictures; evaluation otherwise unchanged | In real fog with a large glow, `SEVERE` 29 → 16 of 30, the rest `UNKNOWN` | Owner decided to keep it; real footage |
| Known faults in packages | TESTED | `check_dependencies.py` | 0 in packages AVYUKT uses | `pip`, `setuptools` are old | ⚠ approval to update |
| PostgreSQL tests | TESTED | | All 468 backend and system tests passed, none skipped; browser 38, demos 8 and 8, integration 15 | | |
| Phone position receiver | TESTED | `receive_location.py` | 22 tests. The full test run found a fault: large requests were sometimes cut off without an answer (2 to 15 of 300). Fixed, then 0 of 1,800 | Real phone | Owner starts the apps |
| Live setup with a phone | TESTED with a pretend phone | `run_phone.py`, `PHONE_SETUP.md` | Rehearsal over real HTTP: 6 of 6, three times; position error -0.5 to -2.1 m | Real phone | Same |
| Adjustable glare limits | TESTED | `haze.py`, `evaluate_glare.py` | 7 settings compared; no better default found | Real footage | |
| Demo ports | TESTED | `run_demo.py`, `run_mobile_demo.py` | Moved from 8000, which another project uses | | |
| 30-minute memory test | TESTED | | **Passed** on `03b0422`: backend -9.3 MB, camera program -11.9 MB, 0 of 3,512 questions failed | Motorcycle program and UNO Q not covered; memory outside RAM not recorded | Repeat on the board |
| Recorded road footage | TESTED on drawn clips | `validate_footage.py`, `FOOTAGE_VALIDATION.md` | 47 tests: rotation, uneven frame times, damage with its times, labels, GPSLogger files, wrong arguments, originals unchanged. Damage also tried on public H.264 and H.265 clips | **Real footage** | Owner gives the path |
| Camera program on the board | TESTED as a rehearsal on the laptop | `run_phone.py --board`, `scripts/board/` | 6 of 6 with the board's folder; SSH part untested | The board | Login |
| Sensor check, board audit | TESTED / IMPLEMENTED | `check_sensors.py`, `audit.sh` | 6 tests with written files; the audit has not run | The board | Login |
| Hardware report | IN_PROGRESS | `HARDWARE_VERIFICATION_REPORT.md` | 3 of 12 partly verified, none fully | | Login, phone, charger label |
| Motorcycle profile and camera calibration | TESTED in simulation | `profile.py`, `calibrate_camera.py`, `profile_report.py`, `motorcycle_profile.yaml` | 21 tests | **All 33 values NOT_MEASURED** | Owner mounts the phone and measures |
| Curves, slow riding, sideways camera, unmeasured camera | TESTED in simulation | `mobile.py`, `motion.py`, `location.py` | 26 tests | Real rides | Mounted footage |
| Phone telemetry | TESTED with written files | `telemetry.py` | Included above | No app sends motion sensors live | Choose a recording app |
| Vision on the board | IN_PROGRESS | `testing/vision_board/` | Runs, 225 ms per picture | Too slow for 5 a second; board lost power under load | Supply first, then speed |
| Start by itself on the board | NOT_STARTED | | | | After the login works |
| Reach the board | HARDWARE_VERIFIED | | Login with a key | | |
| BMP280, BH1750, microcontroller link | HARDWARE_VERIFIED for reading | `mcu/avyukt-sensors` | 12 of 12 real readings each | Reaction to warmth and light, long run | Owner touches and covers the sensors |

## Final checks on 2026-12-24, laptop, simulated input

| Check | Passed | Failed | Skipped |
|---|---|---|---|
| Python, without a database server | 746 | 0 | 192, all PostgreSQL |
| Python, with PostgreSQL (backend and scripts) | 536 | 0 | 0 |
| JavaScript | 30 | 0 | 0 |
| Browser, SQLite | 38 | 0 | 0 |
| Demo, motorcycle demo, phone rehearsal, integration ride | 8, 8, 6, 15 | 0 | 0 |

One mobile demo run failed with `401`, because two demos were started on one port. Run again on its own port, it passed.

## Acceptance list

| # | Requirement | Status |
|---|---|---|
| 1 | Software modules / hardware connections | TESTED / BLOCKED |
| 2 | Unfinished implementation | IN_PROGRESS |
| 3 | Real BMP280 and BH1750 readings | HARDWARE_VERIFIED: 25.5 °C, 1015.7 hPa, 16.7 lx |
| 4 | Phone camera stream | BLOCKED: needs the phone |
| 5 | Microcontroller to Linux | HARDWARE_VERIFIED for the LED test only (2026-12-23), not for sensors |
| 6 | Edge to backend | TESTED |
| 7 | Database | TESTED on SQLite and PostgreSQL |
| 8 | Relevance and rider warning | TESTED |
| 9 | Dashboard with actual data | Real sensor values reach the backend; the camera is still simulated |
| 10 | End-to-end demonstration | TESTED as simulation; BLOCKED with hardware |
| 11 | Faults fixed and tests repeated | TESTED |
| 12 | Final validation report | NOT_STARTED: needs 3, 4, 9 and 10 |

**AVYUKT is not complete.** The chain from phone camera through the UNO Q to a rider has never run on hardware.

## Update 2026-12-25

Newer than the table above: one idle hour on the new charger passed, both sensors answer (107 readings each), and the dashboard runs on the laptop's own network. Phone camera, phone GPS and load on the UNO Q are still open. See the [end-to-end report](../testing/vision_board/END_TO_END_VALIDATION_REPORT.md).

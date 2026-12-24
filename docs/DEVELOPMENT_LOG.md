# AVYUKT Development Log

A record of what was built, what was tested and what does not work. Laptop, simulated, recorded-road and hardware results are always listed separately.

## Status

| Phase | State |
|---|---|
| 0 Documentation | Done |
| 1 Foundation | Done, except that the GitHub checks have never run on GitHub |
| 2 Vision | Built and tested in simulation. **Not complete:** no real road footage yet |
| 3 Event reliability | Done on a laptop. Not tested on the UNO Q |
| 4 Backend | Done on a laptop. Not deployed anywhere |
| 5 Edge-to-backend integration | Done on a laptop with made-up input |
| 6 to 9 | Not started |

## Phase 1: Foundation (2026-12-24)

**Built:** event format 2.0 (severity, optional location, location quality, health events, simulated mark), automatic upgrade of old SQLite files, `roadside` and `mobile` node modes, settings checks, mock BMP280, structured logs, Ruff, secret scan, GitHub Actions file.

| Criterion | Result | Evidence |
|---|---|---|
| 1.1 Valid 1.0 events still accepted | Met | The original 47 backend tests pass unchanged |
| 1.2 Events without GPS stored, never alert | Met | `test_event_without_gps_is_stored_but_never_reaches_a_rider` |
| 1.3 Location without quality refused | Met | `test_missing_location_quality_is_rejected` |
| 1.4 BMP280 changes no hazard result | Met | The sensor is not an input to the pipeline; checked by a test |
| 1.5 No keys or rider positions in logs | Met | `test_logs_describe_requests_without_keys_or_rider_positions` |
| 1.6 Ruff clean; Python 3.11 and 3.13 | Met | 0 errors; 222 passed on 3.11.9 and on 3.13.18 (Windows laptop) |
| 1.7 Roadside logic refused in mobile mode | Met | `test_roadside_pipeline_refuses_to_run_on_a_mobile_node` |

**End-to-end demo (laptop, drawn clip):** all 8 checks passed with format 2.0.

**Known gaps**

- GitHub checks can run only after a push, which needs approval.
- Update the backend before the nodes: an old backend refuses format 2.0.
- The demo's frame time was 54 ms median, against 16 ms recorded on 2026-12-22. Other checks were running at the same time, so this is not a fair comparison. It will be measured properly in Phase 7.

## Phase 2: Vision (2026-12-24)

**Built:** motorcycle pipeline (`edge/avyukt_edge/mobile.py`) with tracking, shake correction, the stopped-vehicle check, visibility without a reference picture and position from the phone; a choice of two detector runtimes; a road simulator; an evaluation script and an end-to-end demo.

**Results, limits and criteria:** [VISION_EVALUATION.md](./VISION_EVALUATION.md). Datasets and debris: [DATASETS.md](./DATASETS.md).

**End-to-end demo (laptop, drawn rides):** all 8 checks passed. The rider behind was warned of the stopped vehicle and of fog; the rider on the other side only of fog.

**Faults found by testing and fixed**

- Vehicles taller or shorter than expected were judged wrongly.
- A vehicle slowly coming into view looked as if it were getting closer.
- The tracker lost steady vehicles because it projected noise forward.
- An event could be "confirmed" but too weak for the backend to warn anyone.

**Known gaps**

- No real footage. Accuracy on roads is unknown.
- The horizon setting must be right to about half a degree, and there is no tool yet to set it.
- Nothing sends the phone's position to the node yet. The node reads it from a file.
- Speed on the UNO Q has not been measured with this pipeline.

## Phase 3: Event reliability (2026-12-24)

**Built:** a disk queue for unsent events (`queue_file` setting), camera, network and queue health events, a logged reason for every dropped event, and a rule against reporting the same vehicle twice.

| Criterion | Result | Evidence |
|---|---|---|
| 3.1 500 events survive a forced stop | Met | 450 delivered once each and 50 recorded as expired: `test_500_events_survive_a_killed_process` |
| 3.2 Same event sent 10 times, stored once | Met | `test_same_event_sent_ten_times_is_stored_once` |
| 3.3 Dropped events counted and logged with a reason | Met | `test_every_dropped_event_is_logged_with_a_reason` |
| 3.4 Damaged queue file set aside, node keeps running | Met | Three tests with damaged files, plus unusable folder and full disk |
| 3.5 Expired events never alert | Met | `test_event_expires_by_server_time` |
| 3.6 One fault event, one recovery event | Met | `test_failure_and_recovery_make_one_event_each` |

A real node was also killed while offline and restarted. Its waiting events arrived once each.

**Values chosen, not yet confirmed by field use**

| Setting | Value |
|---|---|
| Queue size | 1,000 events. Expired ones are dropped first, then the oldest |
| Lifetime of motorcycle events | 10 minutes for vehicles, 5 for visibility |
| Same vehicle | Within 20 m and 2 minutes |
| Fault or recovery reported after | 5 seconds |

**Behaviour changed:** a wrong node key no longer discards events. They wait until the key is corrected or they expire.

**Fault found by testing and fixed:** the node silently used memory instead of the disk queue whenever that queue was empty.

**Known gaps**

- If a fault starts and ends while offline, only the recovery is sent. It says how long the fault lasted.
- The queue file holds hazard positions until they are sent. It is not encrypted.
- "Full disk" was simulated with a database size limit. A real power cut was not tested; the process was killed instead.

## Phase 4: Backend (2026-12-24)

**Built:** PostgreSQL/PostGIS storage beside SQLite, a migration, a tool that copies a SQLite file, node registration, operator actions, late events, merging of reports from several nodes, and a Docker setup that is reachable only from the same computer.

| Criterion | Result | Evidence |
|---|---|---|
| 4.1 Same tests pass on both databases | Met | The API tests run once per database; the original tests are unchanged |
| 4.2 Migrations up, down and up again | Met | Migration test in `test_postgres.py` |
| 4.3 Same search results from both | Met | `test_both_databases_find_the_same_events`, 300 positions |
| 4.4 Spatial index used with 100,000 events | Met | `test_spatial_index_is_used_with_100000_events`; median search 5 ms on the laptop |
| 4.5 Docker setup ready from a clean copy | Met | `scripts/check_compose.py`, run in a fresh clone |
| 4.6 Late events stored, alert only if still valid | Met | Tests in `test_backend_v2.py` and `check_compose.py` |
| 4.7 No rider position stored or logged | Met | Tests of the backend log and tables; the database log was searched by hand once |
| 4.8 Nearby search is still `POST` | Met | API tests |

**Checked with real containers** (`check_compose.py`, 11 checks): one event sent five times is stored once; an event expires by itself; the backend refuses events while the database is down and recovers without a restart; a node that lost power while offline delivers its 20 waiting events once each; events and node keys survive new containers.

**Final run (laptop, simulated input):** 453 Python and 6 JavaScript tests passed, none skipped. Both demos passed 8 of 8 checks on SQLite and on PostgreSQL. The Docker check passed 11 of 11.

**Difference between the databases:** only near the 180 degree meridian, where SQLite can miss hazards on the other side. India is not affected.

**Faults found by review and fixed**

- A strong unconfirmed report and a weak confirmed one could together cause an alert that neither would cause alone.
- An event with a NUL character got "try again later" for ever from PostgreSQL. It is now refused.
- The size limit did not cover the new status-change request.

**Known gaps**

- Plain HTTP and one shared admin token. This setup is not meant for the internet.
- The backend uses the database owner's account, and there are no backups.
- Behind Docker all callers can appear as one address, so they share the rider request limit (600 per minute, about 20 riders).
- Old data is removed when events arrive or an operator looks, not by a timer. A completely idle server keeps it longer.
- Server logs name the node and event id, so log files can still link a motorcycle to an event after the database no longer does.
- If the first of several merged reports expires, the hazard gets a new id and riders may be told again. Closing a merged hazard needs each report to be closed.
- Alerts do not become more careful with age, and the merging distances are estimates. Both need field data.
- The GitHub checks, now with PostgreSQL, have still never run on GitHub.

## Phase 5: Edge-to-backend integration (2026-12-24)

**Built:** 17 delivery tests, which make 56 runs over the different failures and both databases (`tests/test_delivery.py`); a connection that fails on purpose (`scripts/bad_network.py`); one command that takes a drawn ride through every failure (`scripts/run_integration.py`); outage checks with real containers (`check_compose.py --part outages`).

| Criterion | Result | Evidence |
|---|---|---|
| 5.1 One command, pass or fail | Met, with drawn video | `scripts/run_integration.py`, 15 checks in about a minute. No real recording exists yet |
| 5.2 Cuts of 10 s, 2 min and 10 min: all delivered or recorded as expired, none twice | Met | `test_after_a_network_cut_...`, with the clock moved by hand. A real 10 s cut is part of the integration run; 2 and 10 minutes were not waited out in real time |
| 5.3 Restarts lose no saved events | Met | Node killed twice, backend restarted twice and database connections cut repeatedly while sending 150 events; database container killed during delivery |
| 5.4 Video processing continues without a backend | Met | The integration run finds the vehicle while the network is down |
| 5.5 Approaching rider warned, opposite rider not | Met | Integration run and `test_event_reaches_the_rider_behind_...` |

| Asked for | Tested by |
|---|---|
| Offline buffering, recovery | Seven kinds of bad network, three lengths of cut |
| Duplicates | Lost answers; mixed-up repeats of old and new versions |
| Malformed, refused, expired | Six kinds of bad event, each followed by a good one that must arrive |
| GPS missing, stale, invalid, jumping, recovering | `test_location.py`, `test_mobile.py`, integration run |
| Heartbeat and health | Stuck events, failing sensors, faults during an outage, long faults, wrong clock |
| Order and timestamps | Arrival order, exact times on both databases, history that never runs backwards |

**Final run (laptop, made-up input):** 536 Python and 9 JavaScript tests passed, none skipped. On SQLite and on PostgreSQL, both demos passed 8 of 8 checks and the integration run 15 of 15. The Docker checks passed 11 of 11 and 7 of 7.

**Faults found and fixed**

- **Lost warnings:** a Wi-Fi login page answering `200` was taken for the backend, and the event was deleted.
- **Key given away:** a redirect was followed, with the node's key, to whatever address it named.
- An answer that is not valid HTTP, or an error while making a heartbeat, ended the sending thread for good.
- One event that the backend could not store also stopped the heartbeats, so the node looked offline.
- Events from a node whose clock was slightly ahead were deleted.
- After an outage the node could wait 30 s before trying again. Now 10 s at most.
- Fog found without GPS was not reported again when the GPS came back, so nobody was warned.
- GPS jumps and the position 0, 0 were believed.
- Operators could not see GPS loss or a wrong node clock, and faults were shown as "Visibility null".
- Faults longer than 10 minutes were shown as expired. History of late events ran backwards.

**Known gaps**

- Everything ran on one laptop with made-up events, drawn video and simulated failures. No phone, mobile network, UNO Q or road was involved.
- Update the backend before the nodes: an older backend refuses heartbeats with `location_state`.
- A clock that is far wrong still costs events. The UNO Q may start with a wrong clock until it has a network; this must be checked in Phase 8.
- After a wrong GPS reading, the next correct one is ignored too.
- The limits for a jump (70 m/s plus 100 m) and for retries are estimates.
- A roadside node that restarts gives a hazard a new id, so riders may be told twice within a minute.
- The program that brings the phone's position to the node does not exist yet.
- If the database is frozen rather than stopped, requests wait up to about 5 seconds before they are refused, and some may wait until it returns.

## Phase 6: Rider app and operations dashboard (2026-12-24)

**Built:** hazard list and schematic map in the rider app; named connection states; a dashboard with node problems, active hazards, faults and closed hazards; the few API fields these need; tests that drive both pages in an installed Chrome without new packages (`scripts/run_browser_tests.py`).

| Criterion | Result | Evidence |
|---|---|---|
| 6.1 Existing rider tests pass; simulated ride, GPS, speech, vibration still work | Partly met | All 6 pass and the simulated ride works. GPS, speech and vibration were replaced by stand-ins, so only the calls are checked |
| 6.2 Each state has an automated test | Met | `tests/browser/pages.test.mjs`: loading, empty, alert, offline, reconnecting, four bad answers, no GPS, expired |
| 6.3 No state says the road is clear | Met | Existing test, and the wording of the empty list and map |
| 6.4 360 px, 44 px targets, accessibility | Met by automatic checks | Four screen sizes; contrast, names and headings. The checks are our own, not a standard tool, and nobody using a screen reader has tried it |
| 6.5 No requests to other servers | Met | Checked in every browser test |
| 6.6 No touch during a ride | Met in the simulated ride | Hazards, outage and recovery run without a tap |
| 6.7 Phone tests recorded | **Not met** | No phone was used, and HTTPS is not set up |

**Delay from report to announcement:** 0.3 to 2.2 s in 40 measurements on one laptop. Checking every 2 seconds stays; WebSockets are not added.

**Final run (laptop, made-up input):** 556 Python, 29 JavaScript and 33 browser tests passed, none skipped; the browser tests passed on SQLite and on PostgreSQL. On both databases the two demos passed 8 of 8 checks and the integration run 15 of 15. The Docker checks passed 11 of 11 and 8 of 8.

**Faults found and fixed**

- An answer with one broken hazard could have been shown as if it were complete. The whole answer is now refused and the rider is told.
- An active event could be pushed off the dashboard by 100 newer closed ones.
- Closed hazards showed a time without a date, although they can be a week old.
- Old values on the dashboard were too faint to read (contrast 3.3, needed 4.5).
- Refreshing the dashboard took the place of someone using the keyboard.
- Two older checks could fail by chance: a log's time that looked like a coordinate, and a database freeze that came after the last event was delivered.

**Known gaps**

- The map shows no roads, so it cannot show bends, junctions or parallel roads.
- Real GPS, voice, vibration, sunlight, gloves and riding are untested.
- The dashboard lists the latest 100 active and 100 closed events, without search or paging, and has no button for closing a hazard; the API does.
- One admin token is shared by all operators, over plain HTTP.
- The browser tests have run in desktop Chrome only, never on GitHub.

## Phase 7: Security, testing and performance (2026-12-24)

Eight faults found and fixed, the worst being that anyone could avoid the size limit of requests. Eleven points remain open. Results, commands and limits are in the [validation report](PHASE_7_VALIDATION_REPORT.md), the [security audit](PHASE_7_SECURITY_AUDIT.md) and the [performance report](PHASE_7_PERFORMANCE_REPORT.md).

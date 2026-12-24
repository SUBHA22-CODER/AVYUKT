# AVYUKT Development Log

A record of what was built, what was tested and what does not work. Laptop, simulated, recorded-road and hardware results are always listed separately.

## Status

| Phase | State |
|---|---|
| 0 Documentation | Done |
| 1 Foundation | Done, except that the GitHub checks have never run on GitHub |
| 2 Vision | Built and tested in simulation. **Not complete:** no real road footage yet |
| 3 Event reliability | Done on a laptop. Not tested on the UNO Q |
| 4 to 9 | Not started |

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

- The backend still refuses events observed more than 2 minutes ago, so hazards found during a longer offline ride are recorded as refused. Phase 4 changes this.
- If a fault starts and ends while offline, only the recovery is sent. It says how long the fault lasted.
- The queue file holds hazard positions until they are sent. It is not encrypted.
- "Full disk" was simulated with a database size limit. A real power cut was not tested; the process was killed instead.

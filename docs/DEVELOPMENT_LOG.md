# AVYUKT Development Log

A record of what was built, what was tested and what does not work. Laptop, simulated, recorded-road and hardware results are always listed separately.

## Status

| Phase | State |
|---|---|
| 0 Documentation | Done |
| 1 Foundation | Done, except that the GitHub checks have never run on GitHub |
| 2 Vision | Not started |
| 3 to 9 | Not started |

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
- Mobile mode has settings but no vision yet. Starting it stops with a clear message.
- Update the backend before the nodes: an old backend refuses format 2.0.
- The demo's frame time was 54 ms median, against 16 ms recorded on 2026-12-22. Other checks were running at the same time, so this is not a fair comparison. It will be measured properly in Phase 7.

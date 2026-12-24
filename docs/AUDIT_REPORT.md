# AVYUKT Repository Audit

- **Date:** 2026-12-24
- **Commit audited:** `e31c2fe` (`main`, same as `origin/main`)
- **Method:** source files read, all three test suites rerun on a Windows 11 laptop, and one small geometry simulation. No hardware was accessed during this audit.

Related: [System architecture](./SYSTEM_ARCHITECTURE.md) · [Implementation plan](./IMPLEMENTATION_PLAN.md) · [Technical decisions](./TECHNICAL_DECISIONS.md)

## 1. Summary

1. **The software prototype works as designed, for a fixed roadside camera.** All 130 automated tests pass.
2. **The main objective is a motorcycle-mounted camera, and the hazard detection does not support that yet.** In a simulation, a stopped car ahead of a moving bike was never reported, while a car travelling ahead at the bike's own speed was confirmed as a stationary obstruction (section 5).
3. **Much of the rest can be reused:** camera input, camera health, the detector interface, event sending, the API, rider matching and the rider app. Several parts need extending for a moving node.
4. **No real-road accuracy has been measured.** Every accuracy-related test uses synthetic or drawn input.

### Status labels

| Label | Meaning |
|---|---|
| **Verified** | Covered by automated tests that passed in this audit |
| **Unverified** | Code exists, but has not been exercised in the conditions it is meant for |
| **Partial** | Works, but lacks something the target system needs |
| **Missing** | Not implemented |
| **Blocked** | Depends on hardware, data or an external decision |

## 2. Repository structure

| Path | Contents |
|---|---|
| `edge/avyukt_edge/camera/` | Video sources, threaded reader, frame queue, camera health |
| `edge/avyukt_edge/` | Visibility, detection, obstruction tracking, events, publisher, sensor file, node program |
| `edge/tests/` | 7 test files, 77 test cases |
| `backend/avyukt_backend/` | FastAPI app, payload schemas, SQLite store, rider matching |
| `backend/avyukt_backend/static/` | Rider app (`/`) and operations console (`/console`), plain HTML/CSS/JavaScript |
| `backend/tests/` | 47 Python test cases, 6 JavaScript tests |
| `config/node.example.json` | Example node settings |
| `scripts/`, `edge/scripts/` | Demo clip generators and an end-to-end demo |
| `docs/` | Existing documentation, diagrams and images |

Models, clips, databases, `.env` files and real node settings are excluded by `.gitignore`.

## 3. Test results

Run on 2026-12-24 with Python 3.11.9:

| Suite | Command | Result |
|---|---|---|
| Edge | `.venv\Scripts\python -m pytest edge/tests` | **77 passed**, 0 failed |
| Backend | `.venv\Scripts\python -m pytest backend/tests` | **47 passed**, 0 failed, 1 warning |
| Rider app logic | `node --test backend/tests/rider-logic.test.mjs` | **6 passed**, 0 failed |

- The warning is a deprecation notice: FastAPI's test client recommends `httpx2` over `httpx`.
- The end-to-end demo (`scripts/run_demo.py`) was **not** rerun. Its last recorded run is in [TESTING.md](./TESTING.md).
- No test covers a moving camera, one object hiding another, or the full node running against the real detector model.

## 4. Existing functionality

| Component | Status | Evidence and limits |
|---|---|---|
| Video files, reconnects, bounded frame queue | Verified | `test_reader.py`, `test_replay.py`, `test_frames.py` |
| MJPEG stream input | Partial | Tested against a local test server. No real phone has been tried. |
| RTSP stream input | Unverified | Accepted by the URL check only |
| Camera health: disconnected, frozen, dark, bright, low detail, low frame rate | Verified | `test_health.py`, synthetic frames |
| Excessive blur | Partial | Visibility analysis returns `UNKNOWN` for blur. Camera health measures sharpness but does not act on it. |
| Resolution change | Partial | Visibility returns `REFERENCE_MISMATCH`. Camera health does not report it. |
| Visibility classes with a fixed reference | Verified | `test_visibility.py`, synthetic fog, fixed camera only |
| Vehicle, person and animal detection | Partial | YOLOX-nano, 11 COCO classes. Automated tests cover only the missing-model error. |
| Stationary-object logic | Verified | `test_obstruction.py`, fixed camera only |
| Event creation, renewal and clearing | Verified | `test_node.py` |
| Sending with retry and backoff | Verified | `test_node.py`; unsent events are held in memory only |
| Event API, authentication, limits | Verified | `test_api.py` |
| Direction-aware rider matching | Verified | `test_matching.py`; straight-line distance, no road map |
| Rider app display and announcement rules | Verified | `rider-logic.test.mjs`; no browser or phone tests |
| Rider app GPS, speech, vibration, simulated ride | Unverified | Code present, no automated test, never run on a physical phone as far as the records show |
| Operations console | Unverified | Code present, no automated test |
| BMP280 | Partial | A reader for a JSON file is verified. Nothing writes that file yet. |

## 5. Suitability for a motorcycle-mounted camera

The existing README, diagrams and code all describe a **roadside** node. The event format accepts only `source_type: "roadside_camera"`, and node coordinates are fixed values in a settings file.

### 5.1 Simulation of the current stationary-object logic

The unmodified `ObstructionMonitor` was given object boxes calculated from simple camera geometry. Assumptions: 65° horizontal view, camera 1.2 m high, flat road, perfect detections, 5 frames per second, example lane polygon.

| Scenario | Time in view | Result |
|---|---|---|
| Fixed camera, stopped car (control) | 29.8 s | Candidate at 5 s, confirmed at 15 s. Correct. |
| Bike at 14 m/s, stopped car first seen at 80 m | 5.4 s | **Never reported** |
| Bike at 14 m/s, stopped car first seen at 40 m | 2.4 s | **Never reported** |
| Bike at 22 m/s, stopped car first seen at 80 m | 3.4 s | **Never reported** |
| Bike at 14 m/s, car ahead also at 14 m/s | 29.8 s | **Confirmed as a stationary obstruction at 15 s** |

This is a logic check on drawn geometry. It is not evidence of real-road performance, in either direction.

**Conclusion:** the current logic must not run on a moving node. It would miss the hazard and warn about normal traffic. The cause is the fixed-camera assumption, not a coding error.

### 5.2 Other fixed-camera assumptions

| Assumption | Where | Effect on a motorcycle |
|---|---|---|
| Image matches a saved clear-weather picture | `visibility.py` | The view changes constantly, so the comparison is meaningless |
| Lane is a fixed polygon in the image | `node.example.json`, `obstruction.py` | Wrong when leaning, changing lanes or cornering |
| 5 s to become a candidate, 15 s to confirm | `obstruction.py` | Longer than most stopped objects stay in view |
| Node latitude, longitude and road direction are constant | `node.py`, `events.py` | Every event would carry the wrong place |
| Event is renewed every 15 s and expires after 60 s | `events.py` | A bike passes once and cannot renew, so the warning would expire before many followers arrive |
| Health of nearby cameras comes from their fixed position | `app.py` (`coverage`) | "Camera coverage" has a different meaning for passing bikes |

## 6. Missing functionality

- PostgreSQL/PostGIS, SQLAlchemy and database migrations
- Hazard severity
- Events without a location, and a location quality value
- An estimated hazard position (events currently carry the camera's position)
- Separate camera and node health events (health travels in heartbeats today)
- Node registration (nodes are listed in an environment variable)
- An operator action to change an event's status
- Persistent storage of unsent events
- Interactive map and a full nearby-hazard list (the rider app shows one hazard at a time)
- Docker setup, GitHub Actions, linting, type checking
- Structured logs (logs are plain text)
- MCU program for the BMP280
- A `LICENSE` file, although the repository is public

## 7. Technical limitations found in the code

| # | Finding | Location |
|---|---|---|
| L1 | At most 100 unsent events are kept, in memory. A restart loses them; overflow drops the oldest. Losses are counted in heartbeats but not logged individually. | `publisher.py` |
| L2 | A persistent queue alone would not deliver late events. The node drops expired events, and the backend refuses observations older than 120 s with HTTP 410. | `publisher.py`, `app.py` |
| L3 | Unknown fields and other source types are rejected, so any new field needs a planned schema version. | `schemas.py` |
| L4 | The page security policy allows content only from AVYUKT's own server. Online map tiles would be blocked. | `app.py` |
| L5 | Rate limits count by network address, in memory. Riders sharing a mobile network can share one limit, and a restart resets it. | `app.py` |
| L6 | Frame timestamps record arrival, not capture. At 22 m/s, one second of phone and network delay is a 22 m position error. | `camera/frames.py` |
| L7 | The frame sampling rate cannot be changed from the node settings file. | `node.py` |
| L8 | Matching has no road map, so parallel roads, flyovers and sharp bends can cause wrong or missing warnings. | `matching.py` |
| L9 | Search near longitude ±180° is not handled. Not relevant to India. | `store.py` |
| L10 | Some existing documents will be out of date once this architecture is approved: README, `ARCHITECTURE.md`, `HARDWARE.md` and `PLAN.md` describe a roadside node. | `docs/` |

## 8. Hardware constraints

**Available:** Arduino UNO Q (Qualcomm QRB2210 Linux processor and STM32U585 microcontroller), smartphone, BMP280, Windows laptop, Wi-Fi hotspot. **Not available:** GPS module, dedicated camera, dedicated GPU, LiDAR, radar, ultrasonic sensors.

The following comes from earlier hardware sessions. It was not repeated in this audit.

| Finding | Status |
|---|---|
| Board: 4 CPU cores, about 3.7 GB RAM, Debian 13 | Observed |
| Laptop and board on one hotspot: laptop could ping the board; the board's ping to the laptop failed, probably because of Windows Firewall | Observed; firewall cause not tested |
| Microcontroller LED test: 1000 of 1000 Bridge calls correct | Observed |
| The current App Lab image has OpenCV without its `dnn` module, so `detection.py` cannot run there as written | Observed |
| ONNX Runtime replacement gave matching detections on 190 frames of the drawn demo clip (largest score difference 0.0201, largest box difference 0.52 px) | Observed |
| Model-only time, about 172 ms | Average of 10 runs; not a full-pipeline or sustained figure |
| Model-only time by CPU threads, median / P95: 1 thread 430/440 ms, 2 threads 249/261 ms, 3 threads 189/207 ms, 4 threads 161/199 ms | Short runs only |
| Full-pipeline and sustained speed | **Not measured** |

### Power incident

During the short benchmark the board disappeared from USB and Wi-Fi shortly after the 4-thread test, around the start of the full-pipeline test. It stayed off until it was reconnected.

- A later five-minute idle check passed: peak 37.6 °C, stable RAM, no new kernel warnings.
- The USB port reported the `default` current level, the lowest. Arduino recommends a 5 V supply rated for at least 3 A.
- **Insufficient power is the leading suspect, not a proven cause.** The last seconds of logs were lost, and no temperature was saved.
- All board testing is paused ([ADR-010](./TECHNICAL_DECISIONS.md#adr-010-uno-q-testing-is-paused-until-power-is-verified)).

## 9. Model limitations

- YOLOX-nano was trained on COCO. The code uses 11 of its classes: person, bicycle, car, motorcycle, bus, truck, cat, dog, horse, sheep and cow.
- **Rocks, fallen trees, fallen cargo and general debris are not COCO classes.** The current model has no way to report them as such, and this project has no labelled data for them.
- Input is fixed at 416 × 416. Another size needs a newly exported model.
- Distant objects become very small. For a 65° view scaled to 416 pixels wide:

| Object | 10 m | 20 m | 30 m | 50 m |
|---|---|---|---|---|
| Car, 1.8 m wide | 59 px | 29 px | 20 px | 12 px |
| Rock, 0.5 m wide | 16 px | 8 px | 5 px | 3 px |

These are geometry calculations, not detection results. They suggest small debris will be hard to see at a useful distance with this input size.

## 10. Security and privacy

**In place:** separate node keys and admin token, constant-time comparison, strict payload checks, request size and rate limits, security headers, camera address redaction, rider positions sent by `POST` and not stored, 7-day event retention, no video storage.

**Needs attention:**

| Topic | Concern |
|---|---|
| Moving nodes | Heartbeats include the node's position every 5 s and the server stores the latest. On a bike this would reveal the rider's location. Events that carry a node ID could be joined into a route. |
| Transport | The backend speaks plain HTTP. Browsers also refuse GPS access on ordinary HTTP pages. |
| Map tiles | Loading tiles from an outside provider would tell that provider roughly where the rider is. |
| Nearby hazards | Open to anyone, by design, with a rate limit. |
| Admin access | One shared token, kept in browser session storage. |
| Road footage | Faces and number plates will appear in any dataset. Consent, blurring, storage and retention rules are needed before recording. |

No keys, passwords or personal camera addresses were seen in the tracked files read for this audit. A dedicated secret scan is planned for Phase 1.

## 11. Unverified assumptions

1. One phone can act as camera, GPS source and rider display at the same time.
2. A phone streaming app gives usable video, with known delay, while the bike is moving.
3. GPS and heading from the phone are accurate enough to place a hazard.
4. Range and motion can be estimated despite vibration, leaning and braking.
5. The UNO Q can run the full pipeline continuously at a useful rate.
6. A motorcycle can supply the board with stable power.
7. The backend can be reached from the road. A laptop on a private hotspot normally cannot be.
8. Enough riders pass the same place for one bike's detection to help another.

## 12. Risk register

Likelihood and impact are engineering judgement, not measurements.

| ID | Risk | Likelihood | Impact | Response | Phase |
|---|---|---|---|---|---|
| R1 | Moving-camera stationary detection is too unreliable | High | High | Research and a go/no-go decision before building on it; report `UNKNOWN` when unsure | 2 |
| R2 | False warnings distract riders or make them ignore the system | High | High | Measure false alarms; several frames per detection; confirmation from other riders | 2, 7 |
| R3 | Missed hazards give false reassurance | High | High | Never show "road clear"; keep the existing wording rules | All |
| R4 | No suitable labelled data for debris | High | High | Dataset review first; make no debris claims until measured | 2 |
| R5 | UNO Q loses power or crashes under load | Medium | High | Testing paused; verify power, then test in small steps | 8 |
| R6 | One phone cannot do every job at once | Medium | High | Check early on the laptop, before the rider app work | 2, 6 |
| R7 | Hazard location is wrong because of GPS error or video delay | High | High | Store location quality and accuracy; widen matching when uncertain | 1, 4 |
| R8 | Rider routes can be reconstructed | Medium | High | No position in mobile heartbeats; limit how long events link to a node | 1, 4 |
| R9 | Database change breaks working behaviour | Medium | Medium | Both databases must pass the same tests; keep SQLite until then | 4 |
| R10 | Laptop results are mistaken for board results | Medium | Medium | Label every figure with its device | 7 |
| R11 | Roadside behaviour breaks while adding mobile support | Medium | Medium | Keep the 130 existing tests; add mobile logic beside the old logic | 2 |
| R12 | Riders interact with the phone while moving | Medium | High | Voice first; no required touch while riding; first trials off public roads | 6 |

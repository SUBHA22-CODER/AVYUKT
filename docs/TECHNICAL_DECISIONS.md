# AVYUKT Technical Decisions

- **Date:** 2026-12-24
- **Status values:** *Accepted* = decided by the project owner. *Proposed* = recommended here, awaiting approval. *Under evaluation* = needs evidence first.

Related: [Audit](./AUDIT_REPORT.md) · [Architecture](./SYSTEM_ARCHITECTURE.md) · [Plan](./IMPLEMENTATION_PLAN.md)

| ADR | Decision | Status |
|---|---|---|
| 001 | Motorcycle deployment is primary | Accepted |
| 002 | Fixed roadside deployment is optional | Accepted |
| 003 | Existing rider frontend is preserved | Accepted |
| 004 | Moving cameras need motion compensation | Accepted; method under evaluation |
| 005 | BMP280 is not a visibility sensor | Accepted |
| 006 | Event location may be missing or uncertain | Accepted; field values proposed |
| 007 | Event delivery must survive restarts | Accepted; mechanism proposed |
| 008 | Move to PostgreSQL/PostGIS beside SQLite | Accepted |
| 009 | ONNX Runtime as a second detector runtime | Under evaluation |
| 010 | UNO Q testing is paused until power is verified | Accepted |
| 011 | Location handling is privacy-first | Accepted; retention periods proposed |
| 012 | Visibility on a moving camera uses no fixed reference | Accepted; method under evaluation |
| 013 | Debris is unsupported until measured | Accepted |
| 014 | Events from moving nodes have their own lifetime rules | Proposed |

## ADR-001: Motorcycle deployment is primary

- **Context:** AVYUKT is meant for motorcycle riders. The existing code and documents describe a fixed roadside camera.
- **Decision:** The motorcycle-mounted smartphone camera is the main deployment. The architecture is designed around a moving camera.
- **Alternatives:** Roadside first: much easier vision, but not the project's objective. Supporting both equally: spreads limited effort.
- **Consequences:** The current visibility and stationary logic cannot be used on the main deployment. Phase 2 carries the highest technical risk. Existing roadside documents need updating after approval.
- **Status:** Accepted

## ADR-002: Fixed roadside deployment is optional

- **Context:** The prototype already works as a roadside node in tests.
- **Decision:** Keep it as a second mode, chosen explicitly in the node settings. Add no new roadside features for now.
- **Alternatives:** Delete it: loses tested work and a useful comparison. Let one algorithm serve both: the assumptions conflict.
- **Consequences:** The existing 130 tests keep protecting this mode. A node must know its mode, and must refuse to run roadside logic when set to `mobile`.
- **Status:** Accepted

## ADR-003: Existing rider frontend is preserved

- **Context:** The rider app already has GPS, speech, vibration, keeping the screen on, a simulated ride and careful wording rules.
- **Decision:** Extend it step by step with plain JavaScript modules. Do not introduce React, TypeScript, Next.js or Tailwind.
- **Alternatives:** Rebuild in React and TypeScript: better typing and components, but high cost and risk to working behaviour.
- **Consequences:** No build step is needed. Display rules stay separate from the page so they can be tested. Reconsider only if a documented evaluation shows a real benefit.
- **Status:** Accepted

## ADR-004: Moving cameras need motion compensation

- **Context:** The current rule is "did not move in the image for 15 seconds". In a geometry simulation of a moving bike, it never reported a stopped car and wrongly confirmed a car moving at the bike's speed ([audit, section 5](./AUDIT_REPORT.md#5-suitability-for-a-motorcycle-mounted-camera)).
- **Decision:** On a mobile node, an object may be called stationary only after the bike's own movement has been accounted for. If that is not possible, the answer is `UNKNOWN`.
- **Alternatives to evaluate:**
  - Closing-speed check using GPS speed and estimated distance: cheapest, recommended first
  - Sparse optical flow with a road-plane model: recommended as a correction
  - Visual odometry: most complete, likely too expensive for the board
  - Report every detected vehicle: too many false warnings
- **Consequences:** Needs speed, camera height and horizon estimates. Likely limited to short range. May fail its targets, so Phase 2 has a go/no-go point.
- **Status:** Accepted as a requirement; method under evaluation

## ADR-005: BMP280 is not a visibility sensor

- **Context:** The sensor measures temperature and pressure. It does not measure humidity, fog or visibility.
- **Decision:** Readings are context and diagnostics only. They never influence visibility class, confidence or severity.
- **Alternatives:** Infer fog risk from the readings: not justified, especially without humidity.
- **Consequences:** The system works fully without the sensor. A mock source allows development without hardware. A test will confirm that sensor values do not change any hazard result.
- **Status:** Accepted

## ADR-006: Event location may be missing or uncertain

- **Context:** The UNO Q has no GPS. Location depends on the phone, and today's events carry the camera's position rather than the hazard's.
- **Decision:** Location is optional. Each event states its quality (`ESTIMATED`, `NODE_POSITION` or `UNKNOWN`) and an accuracy where known. Coordinates are never invented.
- **Alternatives:** Reject events without GPS: loses useful health and diagnostic information. Reuse the last known position: misleading on a moving bike.
- **Consequences:** Events with unknown location are stored but cannot alert riders. This needs a new schema version, because the current one rejects unknown fields.
- **Status:** Accepted; field names and values proposed

## ADR-007: Event delivery must survive restarts

- **Context:** Unsent events are held in memory, 100 at most. A restart or power loss removes them.
- **Decision:** Save each event to a SQLite file on the node before sending. Remove it only after the backend has accepted or permanently refused it.
- **Alternatives:** Plain text file: harder to keep intact after power loss. Message broker such as MQTT: another service to run, with no present need.
- **Consequences:** Events may be sent more than once, so the backend must keep ignoring duplicates by `event_id`. The backend must also accept late events as history, because it currently refuses anything older than 120 seconds. Flash storage wear and the queue's size limit need testing.
- **Status:** Accepted; mechanism proposed

## ADR-008: Move to PostgreSQL/PostGIS beside SQLite

- **Context:** The current store uses SQLite and a simple latitude/longitude box. Its own comments say a large network needs a geospatial database.
- **Decision:** Add PostgreSQL/PostGIS using SQLAlchemy and Alembic. Keep SQLite until both pass the same storage and API tests.
- **Alternatives:** Stay on SQLite: enough for a demo, weaker for many nodes and spatial search. Replace it immediately: no safe way back.
- **Consequences:** Two stores must be maintained for a time. Docker is needed for local development. Removing SQLite later is a separate decision for the owner.
- **Result (Phase 4):** Both databases pass the same tests. SQLite is still the default. Schema differences are listed in SYSTEM_ARCHITECTURE.md, section 9.
- **Status:** Accepted, built

## ADR-009: ONNX Runtime as a second detector runtime

- **Context:** The OpenCV in the board's current app image lacks the module the detector uses. An ONNX Runtime test version matched the original on 190 drawn frames. Model-only time averaged about 172 ms over 10 runs. Sustained speed is unknown.
- **Decision:** Make the runtime swappable behind the existing `Detector` interface. Keep OpenCV as the default until ONNX Runtime passes the same comparison inside the repository.
- **Alternatives:** An older board image with the module: worked, but slower at 337 ms median. Building OpenCV for the board: harder to maintain. Using the board's graphics processor: not investigated.
- **Consequences:** One added package on the node. Its telemetry must be checked and switched off for deployment, because it printed a telemetry warning during testing.
- **Status:** Under evaluation

## ADR-010: UNO Q testing is paused until power is verified

- **Context:** The board vanished from USB and Wi-Fi during a benchmark. Insufficient power is suspected but not proven. The USB port reported its lowest current level, and Arduino recommends a supply rated for at least 3 A.
- **Decision:** No inference, stress test, benchmark, power change or firmware flashing on the board until its power arrangement is verified and the owner approves.
- **Alternatives:** Retry with fewer CPU cores: may repeat the failure and adds little evidence.
- **Consequences:** Phases 1 to 7 run on the laptop. Laptop figures never stand in for board figures. A future test starts with one core, saves temperature to disk every second, and stops at 70 °C.
- **Status:** Accepted

## ADR-011: Location handling is privacy-first

- **Context:** Rider positions already use `POST` and are not stored. Mobile nodes add a new risk: heartbeats and events could reveal a rider's route.
- **Decision:**
  - Nearby-hazard search stays `POST`.
  - Rider positions are never stored or logged.
  - Mobile heartbeats contain no position.
  - Events carry the hazard's position, and lose their link to the node after a short period.
  - No facial recognition, number-plate reading or stored video.
- **Alternatives:** `GET` with coordinates: exposes locations in addresses and logs. Keep full routes for analysis: not needed for warnings.
- **Consequences:** Tracing old events back to a node becomes harder, which limits investigation of faulty nodes. Outside map tile providers are avoided. The proposed periods are 24 hours for the node link and the existing 7 days for events.
- **Status:** Accepted; retention periods proposed

## ADR-012: Visibility on a moving camera uses no fixed reference

- **Context:** The current method compares images with a saved clear view of the same scene. A moving camera has no such view.
- **Decision:** Mobile nodes use a method that needs no saved scene. Start with image statistics over the road region and time, then compare with a learned classifier.
- **Alternatives:** Dark channel prior, a road and horizon model, or a rolling baseline: all to be compared. Store references for every road: impractical.
- **Consequences:** Needs labelled clips of clear, foggy, rainy, dark and glare conditions. `UNKNOWN` stays a valid answer. No visibility distance is claimed.
- **Status:** Accepted as a requirement; method under evaluation

## ADR-013: Debris is unsupported until measured

- **Context:** The current model has no classes for rocks, trees, cargo or debris, and there is no labelled data.
- **Decision:** Do not describe these as detected until a model has been evaluated on separate real-road clips and meets agreed targets.
- **Alternatives:** Treat any unknown shape as debris: high false-alarm risk without evaluation. Use an online vision service: needs internet and sends road images outside.
- **Consequences:** Needs a dataset review, probably training, and access to more computing power. This may become its own project.
- **Status:** Accepted

## ADR-014: Events from moving nodes have their own lifetime rules

- **Context:** Roadside events last 60 seconds and are renewed every 15. A passing bike sees a hazard once and cannot renew it.
- **Decision:** Mobile events live longer, lose confidence with age, and gain confidence when other bikes report the same hazard. Riding past never clears an event.
- **Alternatives:** Keep 60 seconds: warnings end before many followers arrive. Keep events until an operator closes them: stale warnings.
- **Consequences:** Some warnings will outlast the hazard. The proposed starting values are 10 minutes for obstructions and 5 for visibility, and they need testing.
- **Status:** Proposed

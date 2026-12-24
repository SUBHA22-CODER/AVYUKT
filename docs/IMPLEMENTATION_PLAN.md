# AVYUKT Implementation Plan

- **Date:** 2026-12-24
- **Status:** Phase 0 authorized. **Every later phase needs separate approval.**

Related: [Audit](./AUDIT_REPORT.md) · [Architecture](./SYSTEM_ARCHITECTURE.md) · [Decisions](./TECHNICAL_DECISIONS.md)

## 1. Rules for every phase

- Work on a separate local branch. Nothing is pushed without approval.
- Write a detailed task list before starting, and a failing test before each behaviour change.
- The 130 existing tests keep passing. A test is changed only with a written reason.
- Explain each new package before installing it.
- Report failures as they are. Label every result with its device and type of input.
- Synthetic input proves that logic works. It never counts as real-road accuracy.
- No UNO Q access before Phase 8, and then only with explicit approval.

**A phase is finished when** its acceptance criteria are met with saved command output, a code review has no open serious findings, the documents match the code, and the owner approves.

**Targets marked † are proposals.** They are design goals, not predictions. The owner confirms them before evaluation starts, so they cannot be adjusted to fit the results.

## 2. Order and dependencies

```mermaid
flowchart LR
    P0["0 Documentation"] --> P1["1 Foundation"]
    P1 --> P2["2 Vision"]
    P1 --> P3["3 Event reliability"]
    P1 --> P4["4 Backend"]
    P3 --> P5["5 Integration"]
    P4 --> P5
    P2 --> P5
    P4 --> P6["6 Rider app"]
    P5 --> P7["7 Validation"]
    P6 --> P7
    P7 --> P8["8 UNO Q preparation"]
    P8 --> P9["9 Final review"]
```

Phases run one at a time in number order. Phase 2 has the most uncertainty. If it ends in "no-go" for stationary detection, Phases 3 to 6 still apply, because they do not depend on how a hazard was detected.

---

## Phase 0: Documentation

- **Objective:** an honest shared picture of the current system, the target and the route between them.
- **Tasks:** recheck the repository, rerun the tests, write four documents.
- **Dependencies:** none.
- **Deliverables:** `AUDIT_REPORT.md`, `SYSTEM_ARCHITECTURE.md`, `IMPLEMENTATION_PLAN.md`, `TECHNICAL_DECISIONS.md`.
- **Tests:** the three existing suites, unchanged.
- **Acceptance criteria:**
  - 0.1 `git status` shows exactly four new files and no modified files.
  - 0.2 All 130 existing tests pass.
  - 0.3 No package installed, no hardware accessed, nothing pushed.
  - 0.4 Links between the documents work.
- **Risks:** documents treated as finished work. Labels separate existing from planned.
- **Approval checkpoint:** owner reviews the documents and the open questions in section 3.

## Phase 1: Foundation

- **Objective:** one agreed event format and automatic checks, before new behaviour is added.
- **Tasks:**
  1. Define event schema 2.0: severity, optional location, location quality, accuracy, source type, health event types.
  2. Accept versions 1.0 and 2.0 in the backend.
  3. Add a mock BMP280 source that writes the existing JSON format.
  4. Add structured logs that exclude secrets and rider positions.
  5. Add node mode (`mobile` or `roadside`), and refuse roadside vision logic in mobile mode.
  6. Make the frame sampling rate a setting.
  7. Add Ruff, a secret scan and GitHub Actions.
  8. Update README and existing documents to name the motorcycle deployment as primary.
- **Dependencies:** Phase 0 approval. GitHub Actions runs only after an approved push.
- **Deliverables:** schema and tests, mock sensor, logging, lint settings, workflow file, updated documents.
- **Tests:** valid and invalid events for both versions; null location; mock sensor normal, stale and impossible values; log content checks.
- **Acceptance criteria:**
  - 1.1 Every valid 1.0 event in the current tests is still accepted.
  - 1.2 An event with no GPS is stored with null coordinates and never alerts a rider.
  - 1.3 An event with a location but no location quality is rejected.
  - 1.4 Changing BMP280 values changes no hazard result.
  - 1.5 A test confirms that logs contain no keys and no rider coordinates.
  - 1.6 Ruff reports 0 errors. The full test command passes on Python 3.11 and 3.13.
  - 1.7 Starting roadside vision logic in mobile mode gives a clear error.
- **Risks:** schema changes later are expensive. Review the schema before writing code.
- **Approval checkpoint:** schema 2.0 and severity rules approved before coding; phase report afterwards.

## Phase 2: Vision

- **Objective:** find out, with evidence, what a moving camera can detect reliably.
- **Tasks:**
  1. Put OpenCV and ONNX Runtime behind the existing `Detector` interface.
  2. Review datasets: licence, content, viewpoint, quality. Write privacy rules for any recording.
  3. Choose and lock the evaluation clips and measures. Confirm the targets.
  4. Build a reference-free visibility baseline and compare alternatives.
  5. Evaluate the closing-speed check and sparse optical flow, with visual odometry as optional research.
  6. Compare ByteTrack with the current tracker on the same clips.
  7. Add low-light, occlusion, blur, vibration and moving-camera tests.
  8. Check on the laptop whether a real phone can provide video, location, speed and heading together.
- **Dependencies:** Phase 1; suitable clips; owner decisions on datasets and any training. Phone tests need separate approval.
- **Deliverables:** detector runtimes, visibility baseline, motion-compensation prototype, dataset review, evaluation report, go/no-go recommendation.
- **Tests:** the five simulated cases from the audit; detector comparison; visibility under fog, darkness, glare and blur; tracking through short gaps.
- **Acceptance criteria:**
  - 2.1 Both runtimes agree on the comparison frames: same labels and counts, score difference ≤ 0.03, box difference ≤ 1 px.†
  - 2.2 In simulation, a stopped car is reported at 14 and 22 m/s, and a car moving at the bike's speed is never reported as stationary.
  - 2.3 With unknown speed, or the bike stopped, no stationary hazard is created.
  - 2.4 The evaluation report gives precision, recall and false alarms per hour, with the number of clips and events, by condition and distance.
  - 2.5 Stationary vehicles within 30 m on real daytime clips: precision ≥ 0.90, recall ≥ 0.70.†
  - 2.6 Visibility on real clips: "severe" recall ≥ 0.80, and clear scenes wrongly called severe ≤ 5%.†
  - 2.7 ByteTrack is adopted only if it reduces identity switches or missed events on the same clips, with its extra processing time reported.
  - 2.8 Dataset review states, for each debris type, whether enough usable data exists.
- **Risks:** no suitable data; vibration and leaning defeat the geometry; small objects are not visible early enough.
- **Approval checkpoint:** targets approved **before** evaluation. Then go, limited go or no-go for stationary detection, and a separate decision on debris training.

## Phase 3: Event reliability

- **Objective:** events are not lost silently, repeated or trusted for too long.
- **Tasks:**
  1. Save events to a SQLite queue before sending.
  2. Resume sending after a restart.
  3. Define the size limit and what is dropped first.
  4. Add camera and node health events, sent only when the state changes.
  5. Add lifetime rules for mobile events.
  6. Prevent duplicates on the node.
- **Dependencies:** Phase 1.
- **Deliverables:** disk queue, health events, lifecycle rules and tests.
- **Tests:** stop the process at each step; full queue; damaged queue file; full disk; wrong clock; long offline period.
- **Acceptance criteria:**
  - 3.1 500 queued events survive a forced stop, and all are delivered or recorded as expired after restart.
  - 3.2 Sending the same event 10 times stores it once.
  - 3.3 Every dropped event has a count and a log entry with a reason.
  - 3.4 A damaged queue file is set aside and reported, and detection still starts.
  - 3.5 An expired event never alerts a rider.
  - 3.6 A camera that fails and recovers produces one fault event and one recovery event.
- **Risks:** storage wear on the board; clock errors after power loss.
- **Approval checkpoint:** phase report, with queue size and event lifetime values confirmed.

## Phase 4: Backend

- **Objective:** PostgreSQL/PostGIS storage without losing current behaviour.
- **Tasks:**
  1. Define a storage interface from the existing `Store`.
  2. Run the existing storage and API tests against that interface.
  3. Add SQLAlchemy models, Alembic migrations and spatial search.
  4. Add node registration, event detail, status change, and live and ready checks.
  5. Accept late events as history.
  6. Remove positions from mobile heartbeats, and unlink old events from nodes.
  7. Group matching reports from different nodes.
  8. Add Docker Compose for the backend and database.
- **Dependencies:** Phase 1. Docker Desktop must be running.
- **Deliverables:** models, migrations, endpoints, Compose file, updated API and database documents.
- **Tests:** same suite on both databases; migration up and down; spatial edge cases; database loss; access control.
- **Acceptance criteria:**
  - 4.1 One shared storage and API test suite passes on **both** SQLite and PostgreSQL.
  - 4.2 Migrations run from empty to latest, back to empty, and to latest again without errors.
  - 4.3 Nearby search returns the same events from both databases for a fixed set of at least 200 test positions, apart from documented boundary differences.
  - 4.4 The spatial index is used for nearby search with 100,000 stored events, shown by the query plan.
  - 4.5 `docker compose up` gives a passing ready check from a clean checkout.
  - 4.6 A late event is stored, and alerts only if it has not expired.
  - 4.7 No stored or logged data contains a rider position or a mobile heartbeat position.
  - 4.8 Nearby search remains `POST`.
- **Risks:** differences between databases; migration errors. SQLite stays available.
- **Approval checkpoint:** database schema approved before coding. Removing SQLite is a separate decision.

## Phase 5: Edge-to-backend integration

- **Objective:** the whole path works on recorded video, including when things fail.
- **Tasks:** run node, queue, backend and database together; simulate network cuts, restarts, delays and duplicates; use recorded location data.
- **Dependencies:** Phases 2, 3 and 4.
- **Deliverables:** repeatable integration test and report.
- **Tests:** recorded video from frame to rider response; backend stopped and restarted; node stopped and restarted.
- **Acceptance criteria:**
  - 5.1 One command runs the full recorded-video test and reports pass or fail.
  - 5.2 After network cuts of 10 s, 2 min and 10 min, every event is delivered or recorded as expired, with 0 duplicates stored.
  - 5.3 Restarting the node or backend during sending loses 0 saved events.
  - 5.4 Video processing continues while the backend is off.
  - 5.5 A rider approaching the test hazard is alerted. A rider going the other way is not.
- **Risks:** tests that pass only because of timing. Use controlled clocks where possible.
- **Approval checkpoint:** integration report.

## Phase 6: Rider application

- **Objective:** clear, low-distraction warnings on a phone, keeping what already works.
- **Tasks:**
  1. Add a nearby hazard list and a map with self-hosted tiles.
  2. Complete loading, empty, error and offline states.
  3. Show severity, age and uncertainty.
  4. Improve small-screen layout and accessibility.
  5. Measure alert delay, then decide whether WebSockets are needed.
  6. Test on a real phone over HTTPS.
- **Dependencies:** Phase 4; decision on one phone or two; an HTTPS arrangement.
- **Deliverables:** extended app, tests, phone test record.
- **Tests:** display rules; browser tests for each state; phone tests while stationary, then on foot.
- **Acceptance criteria:**
  - 6.1 All 6 existing rider tests pass, and simulated ride, GPS, speech and vibration still work.
  - 6.2 Each state (loading, empty, error, offline, no GPS, alert) has an automated test.
  - 6.3 No state says or implies that the road is clear.
  - 6.4 No sideways scrolling at 360 px width, touch targets at least 44 px, and automated accessibility check with 0 serious issues.
  - 6.5 The page makes 0 requests to outside servers.
  - 6.6 No touch is needed from starting a ride to ending it.
  - 6.7 Phone model, browser and results are recorded for every phone test.
- **Risks:** phone browsers pause background pages; distraction; map data size.
- **Approval checkpoint:** visual review and phone test report. Riding tests need a separate safety plan.

## Phase 7: Validation and performance

- **Objective:** measured, reproducible results.
- **Tasks:** full test run; laptop benchmarks; detection quality on locked clips; delay and memory measurements; analysis of misses and false alarms.
- **Dependencies:** Phases 5 and 6.
- **Deliverables:** validation report with raw results and commands.
- **Tests:** all suites; 30-minute laptop run; repeated benchmarks.
- **Acceptance criteria:**
  - 7.1 All automated tests pass, with 0 unexplained skips.
  - 7.2 Every figure names the device, input, software version, number of runs, median and P95.
  - 7.3 Laptop results are titled "Laptop" and are not used to predict UNO Q speed.
  - 7.4 In a 30-minute laptop run, memory grows less than 20 MB after the first 5 minutes.†
  - 7.5 Observation to rider response: P95 ≤ 5 s on the laptop with a local network.†
  - 7.6 Every missed event and false alarm in the evaluation clips is listed with a likely cause.
- **Risks:** too few real clips for firm conclusions. Report sample sizes and uncertainty.
- **Approval checkpoint:** validation report.

## Phase 8: UNO Q preparation

- **Objective:** a safe, reversible way to run AVYUKT on the board.
- **Tasks:** power verification checklist; deployment and removal scripts; resource monitor; connection checklist from official documents; step-by-step test procedure.
- **Dependencies:** Phase 7; owner-approved power arrangement.
- **Deliverables:** scripts, checklists, test procedure.
- **Tests:** scripts checked on the laptop first, using a dry-run option. Any board step needs its own approval.
- **Acceptance criteria:**
  - 8.1 Every script has a dry-run option that changes nothing.
  - 8.2 The monitor saves temperature, memory and CPU to disk at least once a second.
  - 8.3 The procedure starts with one core and stops automatically at 70 °C, below 500 MB free RAM, or below 1 GB free on `/`.
  - 8.4 Scripts never open `/dev/ttyHS1`, flash firmware or change power settings.
  - 8.5 Pin connections cite the current official Arduino document.
  - 8.6 If board tests are approved: the power level is recorded first, followed by a short test, and a 30-minute run only if that passes.
- **Risks:** the board fails again; the cause was not power; the pipeline is too slow. Fallback options are a lower frame rate or processing elsewhere.
- **Approval checkpoint:** one approval for the documents, and **another for each board test**.

## Phase 9: Final review

- **Objective:** an honest statement of what AVYUKT can and cannot do.
- **Tasks:** review code, security, privacy, reliability, performance and documents.
- **Dependencies:** all approved phases.
- **Deliverables:** final engineering report, updated limitations, deployment readiness statement.
- **Tests:** full suite, dependency vulnerability check, secret scan, clean installation from the README.
- **Acceptance criteria:**
  - 9.1 No open critical or high-severity finding, or each has a written owner decision.
  - 9.2 A clean checkout can be installed and tested using only the README.
  - 9.3 Every public claim links to a test or measurement.
  - 9.4 Known limitations and untested conditions are listed.
  - 9.5 The report states separately whether AVYUKT is ready for bench demonstration, controlled trials and road use.
- **Risks:** pressure to overstate readiness.
- **Approval checkpoint:** final report. Any release or road trial is a separate decision.

---

## 3. Decisions needed from the owner

| # | Question | Recommendation | Needed before |
|---|---|---|---|
| Q1 | Approve the proposed targets marked †? | Confirm at the start of Phases 2 and 7 | Evaluation |
| Q2 | One phone or two? | Two for early tests; study a single web page | Phase 6 |
| Q3 | Where will road footage come from, and who can consent to it? | Review existing datasets first | Phase 2 |
| Q4 | Is debris training in scope, and on what computer? | Decide after the dataset review | End of Phase 2 |
| Q5 | How will the UNO Q be powered, on the bench and on a bike? | Verify 5 V / 3 A on the bench first | Phase 8 |
| Q6 | Where will the backend run for a road trial? | Laptop for now; decide after Phase 5 | Road trial |
| Q7 | What licence should the public repository have? | Owner's choice | Release |

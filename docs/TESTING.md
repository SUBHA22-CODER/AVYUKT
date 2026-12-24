# Testing and Verification

> Current results are in [DEVELOPMENT_LOG.md](./DEVELOPMENT_LOG.md), and all commands are in the [README](../README.md#15-how-to-run-tests). The runs below are older and kept as a record.

## Latest Verified Automated Runs (2026-12-23)

Environment: Windows 11, Python 3.11.9 (`.venv`), `pytest 9.2.0`, `fastapi 0.168.4`, `opencv-python-headless 5.1.0`, Node.js.

### 1. Python unit & integration tests (edge + backend)

```powershell
.venv\Scripts\python -m pytest -v
```

- **Result:** `124 passed, 1 warning in 27.12s` (0 failed).
- **Warning:** `StarletteDeprecationWarning: Using httpx with starlette.testclient is deprecated; install httpx2 instead.`
- **Coverage:**
  - `edge/tests/test_frames.py`, `test_health.py`, `test_reader.py`, `test_replay.py` — bounded queue, freeze/exposure/detail faults, reconnects, URL validation & redaction.
  - `edge/tests/test_visibility.py` — relative visibility classes, blur/night handling, trends, hysteresis.
  - `edge/tests/test_obstruction.py` — stationary tracking, moving traffic/shoulder/queue suppression, fog-safe preservation.
  - `edge/tests/test_node.py` — event lifecycle, backend contract compatibility, bounded offline retry queue, BMP280 `SensorFile` validation, bad config refusal.
  - `backend/tests/test_api.py` — health, auth, weak-secret refusal, lifecycle, expiry, duplicate suppression, rate/size limits, SQLite failure handling, rider location non-echoing.
  - `backend/tests/test_matching.py` — bearing wrap, distance, ahead/opposite/passed filters, uncertain match fallback.

### 2. Rider web UI decision & announcement logic

```powershell
node --test backend/tests/rider-logic.test.mjs
```

- **Result:** `6 passed, 0 failed` (`97.3ms`).
- Covers: never calling silence "clear road", candidate vs confirmed display, stale GPS/feed outage handling, between-poll expiry, single-announcement + worsening-severity re-announcement, outage announcement once per outage.

### 3. Standalone video pipeline replay check

```powershell
cd edge
..\.venv\Scripts\python -m avyukt_edge.check_camera --file ..\clips\demo.avi
```

- **Result:** `sampled_frames: 380`, `last_sample_s: 75.8`, `malformed_frames: 0`, `samples_per_state: {"ONLINE": 380}`.

### 4. Live local demo server verification (`scripts\run_demo.py --serve`)

- Server started cleanly (calibration outputs generated, camera connected to `demo.avi`).
- Local HTTP probes verified:
  - `GET /api/v1/health` → `200` (54 bytes)
  - `GET /` → `200` (1836 bytes)
  - `GET /console` → `200` (1099 bytes)
- Note: `WARNING camera disconnected: restarting demo.avi` appears when the looping `--loop` clip reaches end-of-file and reconnects.

## Prior Recorded End-to-End Demo Run (2026-12-22)

`scripts/run_demo.py` (laptop, drawn clip — vehicle cut from `samples/dog.jpg` on drawn road with drawn fog). All 8 checks passed; single-run latency/CPU/memory figures are recorded in [`docs/BENCHMARKS.md`](./BENCHMARKS.md). **Not re-run on 2026-12-23** during publication prep.

## NOT TESTED (Pending Hardware / Real Footage)

| Test | Status |
|---|---|
| Live phone IP camera stream (MJPEG / RTSP) | **NOT TESTED** |
| Arduino UNO Q (`ABX00162`) execution & 30-min thermal soak | **NOT TESTED** |
| Physical BMP280 and BH1750, sketch and `Bridge` writer | **NOT TESTED** on hardware; logic tested on a laptop with a pretend bus (`edge/tests/test_mcu_sketch.py`, needs g++) |
| Rider web app on a physical smartphone (GPS, Web Speech, screen wake) | **NOT TESTED** |
| HTTPS reverse-proxy deployment & forwarded client IP rate limiting | **NOT TESTED** |
| Real Indian road footage (fog, rain, night, glare, queue, shoulder, stopped vehicle) | **NOT TESTED** |
| Detection accuracy (precision, recall, false positives per hour) | **NOT TESTED** |

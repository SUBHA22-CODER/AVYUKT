<div align="center">

# AVYUKT

### *One Network. Every Road. Safer Journeys.*

**A cooperative road-hazard detection and early-warning software prototype.**

![Status: Working Software MVP](https://img.shields.io/badge/status-working%20prototype-ffc20e?style=for-the-badge)
![Backend: FastAPI + SQLite](https://img.shields.io/badge/backend-FastAPI%20%2B%20SQLite%20or%20PostgreSQL-009688?style=for-the-badge)
![Edge: Python + OpenCV](https://img.shields.io/badge/edge-Python%20%2B%20OpenCV%20(YOLOX--nano)-5C3EE8?style=for-the-badge)
![Target Board: Arduino UNO Q](https://img.shields.io/badge/target%20board-Arduino%20UNO%20Q%20(partly%20tested)-008184?style=for-the-badge&logo=arduino&logoColor=white)
![License: TBD](https://img.shields.io/badge/license-TBD%20(no%20LICENSE%20file)-lightgrey?style=for-the-badge)

> **Validation status:** A working prototype, tested on a laptop. A real phone streamed live video to the dashboard, and the sensors of a real Arduino UNO Q show light, temperature and pressure there. With recorded real footage from a **fixed camera**, one stopped car became a confirmed hazard and the right simulated rider was warned. **Not shown yet:** a confirmed hazard from a real motorcycle ride, real GPS, a warning to a real rider on the road, or detection accuracy. Details: [validation report](testing/vision_board/REAL_ROAD_VIDEO_END_TO_END_REPORT.md).
>
> **Safety Disclaimer:** *No AVYUKT alert never means the road is clear.* AVYUKT is an advisory demonstrator and must not be relied on for safety.

</div>

---

## AVYUKT in One Minute

A rider cannot see a stopped car behind a bend or in the dark. **AVYUKT lets one camera warn the riders who come next.**

![Two riders on the way to a stopped car: the warned one stops 20 m before it, the other hits it at 30 km/h](docs/images/see-the-difference.png)

*The page "See the difference": a calculated example with assumed values, not a measurement.*

| What you can try | What happens |
| :--- | :--- |
| **Live camera** | An Android phone with the app IP Webcam films, and the laptop finds people, animals and vehicles in the live picture |
| **Your own video** | Upload a road video and watch the analysis in step with it |
| **Ready demonstrations** | A stopped car is confirmed after 15 s, and only the rider coming up behind is warned |
| **Who gets the warning** | The road from above: the hazard, three simulated riders, and whom the server warned, with the seconds left |
| **Spoken warnings** | A tone and a voice, in English, or in **Hindi** where the device has a Hindi voice |
| **Environment now** | Day or night, temperature and air pressure, live from the Arduino UNO Q |
| **See the difference** | Choose speed, sight and a wet road, or take the light measured by the UNO Q, and compare a ride with and without a warning |

**Start it on Windows:** follow the [installation](#10-installation-instructions) once, then double-click `START_AVYUKT.bat`. The tour for visitors is in the [demo guide](docs/DEMO_GUIDE.md#five-minutes-for-judges).

---

## Table of Contents

1. [What Is AVYUKT?](#1-what-is-avyukt)
2. [Problem Statement](#2-problem-statement)
3. [Project Objectives](#3-project-objectives)
4. [Key Features](#4-key-features)
5. [Actual Implemented Architecture](#5-actual-implemented-architecture)
6. [Technology Stack](#6-technology-stack)
7. [Repository Structure](#7-repository-structure)
8. [Installation Prerequisites](#8-installation-prerequisites)
9. [Environment Configuration](#9-environment-configuration)
10. [Installation Instructions](#10-installation-instructions)
11. [How to Run the Backend](#11-how-to-run-the-backend)
12. [How to Run the Edge / Video Processing Pipeline](#12-how-to-run-the-edge--video-processing-pipeline)
13. [How to Access the Rider Web Application](#13-how-to-access-the-rider-web-application)
14. [How to Access the Operations Console](#14-how-to-access-the-operations-console)
15. [How to Run Tests](#15-how-to-run-tests)
16. [Configuration Options](#16-configuration-options)
17. [API Overview and Example Requests](#17-api-overview-and-example-requests)
18. [Current Implementation Status](#18-current-implementation-status)
19. [Hardware Integration Requirements](#19-hardware-integration-requirements)
20. [UNO Q Compatibility and Limitations](#20-uno-q-compatibility-and-limitations)
21. [BMP280 Integration Status](#21-bmp280-integration-status)
22. [Security and Privacy](#22-security-and-privacy)
23. [Known Limitations](#23-known-limitations)
24. [Roadmap](#24-roadmap)
25. [Contribution Guidelines](#25-contribution-guidelines)
26. [License and Third-Party Attribution](#26-license-and-third-party-attribution)

---

## 1. What Is AVYUKT?

**AVYUKT** is a cooperative road-hazard detection and early-warning system for motorcycle riders. **The main target is a smartphone camera mounted on a motorcycle**, warning the riders who come behind. That mode is under development; see [`docs/SYSTEM_ARCHITECTURE.md`](docs/SYSTEM_ARCHITECTURE.md) and the honest progress record in [`docs/DEVELOPMENT_LOG.md`](docs/DEVELOPMENT_LOG.md).

**What works today is the optional fixed-camera mode.** A roadside camera node watches a calibrated lane segment for **reduced visibility** (fog/haze) and **stationary vehicles/obstructions**, sends short-lived structured events over HTTP to a backend API, and a rider's browser app speaks a warning when a confirmed hazard lies ahead in their direction of travel.

It operates without requiring in-vehicle V2X hardware across legacy vehicles and two-wheelers.

---

## 2. Problem Statement

Published figures from the Ministry of Road Transport and Highways (MoRTH) *Road Accidents in India* reports illustrate the scale of road trauma in India:

| Metric | 2022 | 2023 |
| :--- | ---: | ---: |
| Total reported road accidents | 4,61,312 | 4,80,583 |
| Total fatalities | 1,68,491 | 1,72,890 |
| Total injuries | 4,43,366 | 4,62,825 |
| Accidents in foggy / misty weather *(MoRTH/PIB)* | ~34,262 | *(verify in full 2023 table)* |

Two recurring hazard patterns sharply compress reaction time:
- **Deteriorating visibility:** Dense fog, haze, rain, smoke, or dust reduce stopping sight distance.
- **Stationary lane obstructions:** Stalled or stopped vehicles inside active travel lanes create severe rear-end collision risks, especially when visibility is poor.

---

## 3. Project Objectives

1. Detect degraded visibility relative to a clear-weather reference frame without falsely flagging camera faults (covered lens, frozen stream, darkness, glare, defocus) as clear roads.
2. Detect objects stopped inside a calibrated lane polygon with temporal confirmation and queue suppression (3+ stopped vehicles treated as a possible queue).
3. Publish short-lived, expiring hazard events with node heartbeats over authenticated HTTP, buffering updates when offline.
4. Match hazards strictly to riders approaching ahead in the affected direction (while treating visibility degradation as affecting all directions ahead).
5. Deliver concise visual and spoken warnings via a browser app that explicitly discloses coverage, staleness, and outages — never implying "clear road" on silence.
6. Provide an authenticated operations console showing node health, camera state, resource metrics, optional BMP280 context, and event state history.

---

## 4. Key Features

### Implemented in software today
- **Camera ingestion & health monitoring (`edge/avyukt_edge/camera/`):**
  - Supports video file replay (`VideoFileSource`) and network MJPEG/RTSP streams (`NetworkStreamSource`; MJPEG tested with a real phone, RTSP untested).
  - Bounded frame queue with stale-frame dropping and exponential backoff reconnection.
  - Detects `ONLINE`, `DEGRADED` (`LOW_DETAIL`, low FPS, suspected freeze), `DISCONNECTED`, `FROZEN`, `UNDEREXPOSED`, and `OVEREXPOSED`.
  - Redacts credentials and query tokens in logged camera URLs (`redact_url`).
- **Relative visibility analyser (`edge/avyukt_edge/visibility.py`):**
  - Compares per-block contrast, gradient, and brightness against a saved clear-weather reference (`setup_node`).
  - Outputs `CLEAR`, `REDUCED`, `SEVERE`, or `UNKNOWN` with trend (`IMPROVING`, `STABLE`, `DETERIORATING`, `UNKNOWN`) and hysteresis/smoothing.
  - Distinguishes defocus/blur and night/dark scenes (`UNKNOWN`) from fog.
- **Stationary obstruction detector & tracker (`edge/avyukt_edge/detection.py`, `obstruction.py`):**
  - Runs `YOLOX-nano` ONNX via OpenCV DNN (`cv2.dnn.readNetFromONNX`) on CPU for COCO lane-blocking classes (`person`, `bicycle`, `car`, `motorcycle`, `bus`, `truck`, `cat`, `dog`, `horse`, `sheep`, `cow`).
  - IoU overlap tracker with ground-contact shift threshold, lane polygon overlap check, `CANDIDATE` (5 s) → `CONFIRMED` (15 s) staging, queue suppression (`queue_size=3`), and fog-safe suppression (does not clear an obstruction hidden by severe fog).
- **Event ledger & offline-safe publisher (`edge/avyukt_edge/events.py`, `publisher.py`):**
  - Deduplicated event keys, 60 s expiry renewed every 15 s while active, `CLEARED` transitions when safe.
  - Background HTTP sender with bounded backlog (`max_pending=100`), newest-version coalescing, expiry dropping, and exponential backoff with jitter.
  - Sends heartbeats every 5 s with camera health, FPS, median/P95 latency, CPU %, RSS memory MB, publish counters, and optional BMP280 `sensor` reading.
- **Backend API & storage (`backend/avyukt_backend/`):**
  - SQLite by default, or PostgreSQL/PostGIS with migrations and a spatial index. Both pass the same tests.
  - Nodes can be registered and revoked by an operator; an operator can also close an event.
  - FastAPI factory (`avyukt_backend.app:from_environment`) with strict Pydantic validation (`extra="forbid"`, `allow_inf_nan=False`).
  - Bearer token auth with constant-time comparison (`hmac.compare_digest`), per-node ownership check, minimum 16-char distinct secrets.
  - In-memory sliding-window rate limiting, body-size guard (16 KB), `Content-Length` check, security headers (`CSP`, `nosniff`, `no-referrer`, `no-store`).
  - SQLite WAL-mode storage with bounding-box spatial lookup, 7-day retention sweep, `event_state_history`, and `EXPIRED` transitions.
  - Direction-aware matching (`matching.py`): drops events >1 km away, behind rider, or opposite carriageway (>90° off for directional hazards); marks poor GPS, low speed (<2.5 m/s), uncertain heading, or unknown direction as `UNCERTAIN` (alert only within 500 m); alerts only `CONFIRMED` events with confidence ≥ 0.4.
- **Rider web app (`/`) & operations console (`/console`):**
  - Static HTML/CSS/ES modules served directly by FastAPI (no bundler required).
  - Rider app supports live geolocation or **Simulate a ride**, displays GPS/feed/camera coverage states, lists nearby hazards with severity, age and direction, draws them on a schematic map (distance and direction, **not a road map**), speaks each alert once (re-announcing only on worsening severity, e.g., `REDUCED` → `SEVERE`), and announces feed/GPS outages.
  - Operations console authenticates with `AVYUKT_ADMIN_TOKEN` and displays registered nodes with their problems first (offline, camera, GPS loss, wrong clock, revoked key), and active hazards, active faults and closed hazards with their history. Old values are marked when the server stops answering.

### Not yet implemented / hardware-dependent
- Detection running permanently on the Arduino UNO Q (`ABX00162`): only short runs were done.
- Real GPS from the phone together with its camera: written, not tested on a ride.
- Real road footage dataset, ground-truth labels, and precision/recall evaluation.
- HTTPS/TLS termination (backend serves plain HTTP; deploy behind a reverse proxy for real use).
- Native mobile app (background alerts) and road-map matching (parallel roads, flyovers).

---

## 5. Actual Implemented Architecture

```text
Video source (demo clip / file / MJPEG or RTSP URL)
  -> edge/avyukt_edge/node.py
       CameraReader (bounded queue, health checks, reconnect)
         -> VisibilityAnalyser (clear-weather reference comparison)
         -> YoloxDetector (OpenCV DNN, yolox_nano.onnx)
              -> ObstructionMonitor (lane polygon, stationary tracking, queue filter)
         -> EventLedger + Publisher (HTTP POST, 5s heartbeat, bounded retry queue)
         -> optional SensorFile (BMP280 JSON contract)
  -> HTTP JSON (Authorization: Bearer <node key>)
  -> backend/avyukt_backend/app.py (FastAPI)
       storage.py -> store.py (SQLite) or postgres.py (PostgreSQL + PostGIS)
       matching.py (distance, bearing, direction, uncertainty rules)
  -> Browser clients (served from backend/avyukt_backend/static/)
       /         Rider web app (POST /api/v1/events/nearby every 2 s, speech synthesis)
       /console  Operations console (GET /api/v1/nodes, GET /api/v1/events)
```

For the full **implemented** vs **target hardware** architecture (including preserved diagrams under `docs/diagrams/` and `docs/images/`), see [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md).

---

## 6. Technology Stack

| Layer | Implemented Technology | Notes |
| :--- | :--- | :--- |
| **Edge runtime** | Python 3.11 | Tested on Python 3.11.9 (Windows 11) |
| **Computer vision** | `opencv-python-headless` (`>=4.10,<6`), `numpy` (`>=1.26`) | Runs `yolox_nano.onnx` on CPU via OpenCV DNN |
| **Process metrics** | `psutil` (`>=5.9`) | Reports CPU % and RSS memory MB in heartbeats |
| **Backend API** | `fastapi` (`>=0.115,<1`), `uvicorn` (`>=0.34,<1`) | Pydantic v2 validation, OpenAPI docs disabled |
| **Database** | SQLite (default), or PostgreSQL 16 + PostGIS 3.4 (`sqlalchemy`, `alembic`, `psycopg`) | Events are kept for 7 days in both |
| **Frontend** | Plain HTML, CSS, ES modules (`rider.js`, `console.js`) | No build step; Web Speech API for voice alerts |
| **Testing** | `pytest` (`>=8`), `httpx` (`>=0.28`), Node.js `node --test` | Latest results: [`docs/DEVELOPMENT_LOG.md`](docs/DEVELOPMENT_LOG.md) |
| **Target edge board** | Arduino UNO Q (`ABX00162`) | Sensors read live; detection in short runs only |

---

## 7. Repository Structure

```text
AVYUKT/
├── README.md
├── .gitignore
├── .env.example                 # Environment variable template (no real secrets)
├── pytest.ini                   # pytest test paths and pythonpath
├── requirements-dev.txt         # Combined edge + backend + test dependencies
├── compose.yml                  # Backend + PostgreSQL on this computer
├── compose.test.yml             # Throwaway database for the tests
├── config/
│   └── node.example.json        # Example roadside node configuration
├── backend/
│   ├── requirements.txt
│   ├── avyukt_backend/
│   │   ├── app.py               # FastAPI app factory, routes, auth, rate limits
│   │   ├── matching.py          # Distance, bearing, direction, uncertainty rules
│   │   ├── schemas.py           # Strict Pydantic request models
│   │   ├── storage.py           # What the API needs from a database
│   │   ├── store.py             # SQLite storage
│   │   ├── postgres.py          # PostgreSQL/PostGIS storage
│   │   ├── database.py          # Migration and copy commands
│   │   ├── migrations/          # PostgreSQL table definitions
│   │   └── static/              # Rider web app (/) and operations console (/console)
│   └── tests/
│       ├── test_api.py
│       ├── test_matching.py
│       └── rider-logic.test.mjs
├── edge/
│   ├── requirements.txt
│   ├── avyukt_edge/
│   │   ├── node.py              # Node entrypoint and Pipeline orchestration
│   │   ├── camera/              # config, frames, health, reader, sources
│   │   ├── visibility.py        # Reference-based relative visibility analyser
│   │   ├── detection.py         # YOLOX-nano ONNX OpenCV DNN wrapper
│   │   ├── obstruction.py       # Overlap tracker and stationary lane filter
│   │   ├── events.py            # Event lifecycle ledger
│   │   ├── publisher.py         # Background HTTP sender and retry queue
│   │   ├── sensors.py           # Optional BMP280 and BH1750 JSON file reader
│   │   ├── receive_location.py  # Takes the phone's GPS position over the hotspot
│   │   ├── mcu_sensors.py       # Checks and converts the microcontroller's messages
│   │   ├── setup_node.py        # Clear-weather reference calibration CLI
│   │   └── check_camera.py      # Standalone clip/stream health check CLI
│   ├── scripts/
│   │   └── make_synthetic_clip.py
│   └── tests/                   # 7 pytest modules
├── scripts/
│   ├── make_demo_clip.py        # Generates drawn demo.avi and clear.avi
│   ├── measure_performance.py   # Backend speed, with fixed limits
│   ├── measure_memory.py        # Memory over time, with fixed limits
│   ├── run_browser_tests.py     # Both pages in a real browser, every state
│   ├── run_integration.py       # One ride through every kind of failure
│   ├── bad_network.py           # A connection that fails on purpose, for tests
│   ├── check_compose.py         # Docker setup and outages
│   ├── validate_footage.py      # Recorded road videos: report, events, annotated video
│   ├── board/                   # Read-only audit and launcher for the UNO Q
│   ├── run_phone.py             # Everything with a phone as camera and GPS (--rehearse: pretend phone)
│   └── run_demo.py              # Full demo orchestrator (--serve to keep running)
└── docs/
    ├── ARCHITECTURE.md          # Implemented + target architecture
    ├── API.md                   # Endpoints, schemas, error codes, matching rules
    ├── BENCHMARKS.md            # Recorded single-run laptop metrics & caveats
    ├── HARDWARE.md              # Arduino UNO Q specs, pin safety, BMP280 contract
    ├── LIMITATIONS.md           # Redirect/summary pointing to SAFETY_AND_LIMITATIONS.md
    ├── PLAN.md                  # Phase status and engineering decisions
    ├── SAFETY_AND_LIMITATIONS.md
    ├── TESTING.md               # Verified test runs and pending hardware matrix
    ├── diagrams/                # Editable Mermaid (.mmd) and SVG sources
    └── images/                  # Rendered architecture & wiring PNGs
```

Not committed to Git (ignored by `.gitignore`): `.venv/`, `.env`, `*.db`, `*.db-*`, `models/`, `samples/`, `clips/`, and `/config/*.json` (except `node.example.json`).

---

## 8. Installation Prerequisites

- **Python 3.11** (tested on Python 3.11.9 on Windows 11).
- **Node.js** (required only to run `backend/tests/rider-logic.test.mjs`).
- **`curl`** or a browser to download the public YOLOX assets (not committed to Git).
- **Network access** during initial dependency and asset installation.

---

## 9. Environment Configuration

The application reads environment variables directly from `os.environ` (it does not auto-load `.env` files). See [`.env.example`](.env.example) for the complete template.

| Variable | Used by | Requirement | Description |
| :--- | :--- | :--- | :--- |
| `AVYUKT_NODE_KEYS` | Backend | Required | Comma-separated `NODE_ID=KEY` pairs. Every key must be ≥ 16 characters and unique. |
| `AVYUKT_ADMIN_TOKEN` | Backend | Required | Admin bearer token for `/console`, `GET /api/v1/nodes`, and `GET /api/v1/events`. Must be ≥ 16 characters and distinct from all node keys. |
| `AVYUKT_DATABASE` | Backend | Optional | SQLite file (default `avyukt.db`) or a `postgresql://` address. |
| `AVYUKT_NODE_KEY` | Edge node | Required | Secret matching this node's entry in `AVYUKT_NODE_KEYS`. |
| `AVYUKT_CAMERA_URL` | Edge node / `check_camera` | Required unless `--file` is passed | Live MJPEG or RTSP camera URL. |

---

## 10. Installation Instructions

Run every command from the project root directory.

### Windows (PowerShell)

```powershell
py -3.11 -m venv .venv
.venv\Scripts\python -m pip install -r requirements-dev.txt
```

Download the two external Apache 2.0 assets (not committed to Git):

```powershell
New-Item -ItemType Directory -Force -Path models, samples | Out-Null
curl.exe -L -o models/yolox_nano.onnx https://github.com/Megvii-BaseDetection/YOLOX/releases/download/0.1.1rc0/yolox_nano.onnx
curl.exe -L -o samples/dog.jpg https://raw.githubusercontent.com/Megvii-BaseDetection/YOLOX/main/assets/dog.jpg
```

### See it in the browser (no camera needed)

Double-click **`START_AVYUKT.bat`**. The dashboard opens; paste the token with Ctrl+V. Connect a phone as live camera, upload your own road video, or choose a ready demonstration. More in the [demo guide](docs/DEMO_GUIDE.md#the-admin-website).

### Automatic end-to-end check

Run the automated ~2-minute demo check (generates `clips/demo.avi` and `clips/clear.avi` if missing, calibrates, starts backend and edge node as separate processes, checks rider alerts, prints pass/fail):

```powershell
.venv\Scripts\python scripts\run_demo.py
```

Keep the demo running interactively (`--loop` replays the clip until Ctrl+C):

```powershell
.venv\Scripts\python scripts\run_demo.py --serve
```

The script prints the rider URL, console URL, and the path to the temporary admin token file (`clips\demo-run\admin-token.txt`), which is deleted when the script exits.

---

## 11. How to Run the Backend

Use your own randomly generated keys (≥ 16 characters each, all distinct).

```powershell
cd backend
$env:AVYUKT_NODE_KEYS = "NODE-01=<your-node-key-min-16-chars>"
$env:AVYUKT_ADMIN_TOKEN = "<your-admin-token-min-16-chars>"
$env:AVYUKT_DATABASE = "avyukt.db"
..\.venv\Scripts\python -m uvicorn --factory avyukt_backend.app:from_environment --no-access-log
```

Add `--host 0.0.0.0` only when connecting a node from another device on a trusted private network. Do not expose plain HTTP directly to the public internet.

### With PostgreSQL, in Docker

Needs Docker Desktop. The backend is reachable only from this computer, at `http://127.0.0.1:8010`; the database is not reachable at all.

```powershell
.venv\Scripts\python scripts/make_env.py     # once: writes .env with random keys
docker compose up -d --build --wait          # start; also creates or updates the tables
docker compose down                          # stop; the data is kept
```

`docker compose down --volumes` also **deletes the data**. Keep the `.env` file: the database only accepts the password it was created with. The admin token for `/console` is in that file.

To copy an existing SQLite file into any PostgreSQL database, set `AVYUKT_DATABASE` to its address and run this from `backend`:

```powershell
..\.venv\Scripts\python -m avyukt_backend.database upgrade
..\.venv\Scripts\python -m avyukt_backend.database copy-sqlite avyukt.db
```

---

For a guided demonstration see [`docs/DEMO_GUIDE.md`](docs/DEMO_GUIDE.md), for a phone [`docs/PHONE_SETUP.md`](docs/PHONE_SETUP.md), for recorded road videos [`docs/FOOTAGE_VALIDATION.md`](docs/FOOTAGE_VALIDATION.md). The planned installation is in [`docs/MOTORCYCLE_DEPLOYMENT_SPEC.md`](docs/MOTORCYCLE_DEPLOYMENT_SPEC.md). What works on hardware is in [`docs/HARDWARE_VERIFICATION_REPORT.md`](docs/HARDWARE_VERIFICATION_REPORT.md).

## 12. How to Run the Edge / Video Processing Pipeline

1. **Create node config:** Copy `config/node.example.json` to `config/node.json` and update `node_id`, `latitude`, `longitude`, `road_direction_deg` (direction of travel in degrees from north), `lane_polygon`, `visibility_region`, and `backend_url`.
2. **Calibrate clear-weather visibility reference:** Record at least 10–15 s in clear weather, then run:
   ```powershell
   cd edge
   ..\.venv\Scripts\python -m avyukt_edge.setup_node --config ../config/node.json --file <clear-clip.avi>
   ```
   Inspect the generated `lane_preview.png` (red = `lane_polygon`, blue = `visibility_region`). Re-run whenever the camera moves.
3. **Optional standalone camera health check:**
   ```powershell
   cd edge
   ..\.venv\Scripts\python -m avyukt_edge.check_camera --file <clip.avi>
   # or, with AVYUKT_CAMERA_URL set:
   ..\.venv\Scripts\python -m avyukt_edge.check_camera --seconds 30
   ```
4. **Start the edge node:**
   ```powershell
   cd edge
   $env:AVYUKT_NODE_KEY = "<your-node-key-min-16-chars>"
   # Live stream from a phone:
   $env:AVYUKT_CAMERA_URL = "http://<phone-ip>:<port>/video"
   ..\.venv\Scripts\python -m avyukt_edge.node --config ../config/node.json
   # Or replay a recorded clip:
   ..\.venv\Scripts\python -m avyukt_edge.node --config ../config/node.json --file <clip.avi> --loop
   ```

---

## 13. How to Access the Rider Web Application

Open `http://127.0.0.1:8000/` in a browser. With `run_demo.py --serve` the port is 8010.

- Click **Simulate a ride** to test against the demo clip without GPS.
- Click **Start ride** for live browser geolocation (browsers require `HTTPS` or `localhost`; for an untested USB bench test on Android, `adb reverse tcp:8000 tcp:8000` lets the phone open `http://localhost:8000`).
- Keep the page open with the screen on. Background tabs are paused by mobile browsers.

---

## 14. How to Access the Operations Console

Open `http://127.0.0.1:8000/console` and enter the admin token:
- With `START_AVYUKT.bat` the port is 8011 and the token is in `clips\dashboard\dashboard-token.txt`.
- When using `scripts\run_demo.py --serve`, read the ephemeral token from the file path printed in stdout (`clips\demo-run\admin-token.txt`).
- When running the backend directly, enter your `AVYUKT_ADMIN_TOKEN`.

The console displays each node's online status, camera state/reasons, FPS, median/P95 latency, CPU %, memory MB, publish/reject counters, visibility class/trend, optional BMP280 status, node problems, and active and closed hazards with their history. Open **All values** on a node for the details.

---

## 15. How to Run Tests

```powershell
# Python unit and integration tests (edge + backend)
.venv\Scripts\python -m pytest -v

# The PostgreSQL tests are skipped, and listed as skipped, unless this is running:
docker compose -f compose.test.yml up -d --wait
docker compose -f compose.test.yml down

# Docker setup, restarts, outages and offline delivery (one to two minutes each)
.venv\Scripts\python scripts/check_compose.py --part setup
.venv\Scripts\python scripts/check_compose.py --part outages

# One drawn ride through network, power, GPS and backend failures (about a minute)
.venv\Scripts\python scripts/run_integration.py

# Logic of the rider app and the operations console
node --test backend/tests/rider-logic.test.mjs backend/tests/rider-map.test.mjs backend/tests/console-logic.test.mjs

# Both pages in an installed Chrome or Edge, without a window (about a minute)
.venv\Scripts\python scripts/run_browser_tests.py --screenshots clips/browser

# Speed of the backend, and memory over time. Both have fixed limits and end by themselves
.venv\Scripts\python scripts/measure_performance.py
.venv\Scripts\python scripts/measure_memory.py --minutes 30
```

See [`docs/TESTING.md`](docs/TESTING.md) for verified test run outputs (latest results are in [`docs/DEVELOPMENT_LOG.md`](docs/DEVELOPMENT_LOG.md)) and the list of tests still pending hardware and real footage.

Checks that also run on GitHub (`.github/workflows/checks.yml`):

```powershell
.venv\Scripts\ruff check .
.venv\Scripts\python scripts/check_secrets.py
```

To develop without a sensor, run `python -m avyukt_edge.mock_bmp280 --output <file>` and set `sensor_file` to that file. Its values are invented and marked `simulated`.

Logs are one JSON object per line. Set `AVYUKT_LOG_FORMAT=text` for short terminal output.

---

## 16. Configuration Options

`config/node.example.json` fields (parsed by `NodeConfig.load` in `edge/avyukt_edge/node.py`):

| Key | Purpose |
| :--- | :--- |
| `node_id` | Unique identifier matching `AVYUKT_NODE_KEYS` |
| `label` | Human-readable label shown in the operations console |
| `mode` | `roadside` (fixed camera, default) or `mobile` (motorcycle). A mobile node refuses fixed-camera settings such as position, lane polygon and visibility reference. See `config/mobile.example.json` |
| `camera` | Mobile only: `hfov_deg` (horizontal view), `height_m` (above the road) and `horizon` (its height in the picture, 0 is the top). The horizon must be right to about 0.01 |
| `camera_measured` | Mobile only: `false` keeps every hazard unconfirmed, because the camera's place was not measured |
| `haze` | Mobile only: limits for fog and glare, see [`docs/PHONE_SETUP.md`](docs/PHONE_SETUP.md) |
| `location_file` | Mobile only: JSON file with the phone's latest position, speed and heading. Without it, stopped vehicles are never reported |
| `queue_file` | File that keeps unsent events through a restart or power cut. Without it they are in memory only |
| `detector_runtime` | `opencv` (default) or `onnxruntime`, which needs `edge/requirements-onnx.txt` |
| `camera_id` | Name of the camera on this node (default `camera-1`) |
| `sample_fps` | Frames analysed per second (default `5`, maximum `30`) |
| `simulated` | `true` marks every event and heartbeat as not real. The demo sets it |
| `latitude`, `longitude` | Fixed camera location (decimal degrees) |
| `road_direction_deg` | Travel direction of watched lane, `[0, 360)` degrees from north (or `null`) |
| `backend_url` | Base HTTP(S) URL of the backend |
| `model` | Path to `yolox_nano.onnx` (resolved relative to config file) |
| `visibility_reference` | Path to saved clear-weather reference JSON |
| `visibility_region` | Normalized `[[x, y], ...]` polygon (`0–1`) for visibility checks |
| `lane_polygon` | Normalized `[[x, y], ...]` polygon (`0–1`) for active lane obstruction |
| `sensor_file` | Optional path to BMP280 JSON file (`null` to disable) |
| `visibility_confirm_s` | Seconds of poor visibility before publishing (default `5.0`) |
| `obstruction` | Overrides for `ObstructionConfig` (`candidate_s`, `confirm_s`, `max_shift`, `min_lane_overlap`, `min_hit_ratio`, `min_confidence`, `lost_after_s`, `match_iou`, `queue_size`) |
| `visibility` | Overrides for `VisibilityConfig` (`clear_above`, `severe_below`, `hysteresis`, `smoothing_s`, `min_samples`, `trend_window_s`, `trend_min_s`, `trend_per_s`, `blur_ratio`, `min_brightness_ratio`) |

All camera health thresholds live in `edge/avyukt_edge/camera/config.py`, and backend matching/rate-limit defaults live in `backend/avyukt_backend/matching.py` and `app.py`. **All thresholds are uncalibrated starting points.**

---

## 17. API Overview and Example Requests

Full contract, error codes, and event state rules are in [`docs/API.md`](docs/API.md). OpenAPI/Swagger UI is intentionally disabled (`docs_url=None, redoc_url=None, openapi_url=None`).

| Method & Route | Auth | Purpose |
| :--- | :--- | :--- |
| `GET /api/v1/health`, `/health/ready` | Open | Backend and database check |
| `GET /api/v1/health/live` | Open | The program is running |
| `POST /api/v1/nodes/register` | Bearer admin token | Create a key for a node |
| `DELETE /api/v1/nodes/{id}/key` | Bearer admin token | Revoke that key |
| `GET /api/v1/events/{id}` | Bearer admin token | One event with its history |
| `PATCH /api/v1/events/{id}/status` | Bearer admin token | Close an event |
| `POST /api/v1/events` | Bearer node key | Create, renew, or close a hazard event |
| `POST /api/v1/nodes/heartbeat` | Bearer node key | Report node & camera health (every 5 s) |
| `POST /api/v1/events/nearby` | Open (rate limited) | Query hazards ahead of a rider (position not stored) |
| `GET /api/v1/nodes` | Bearer admin token | Current status of all nodes |
| `GET /api/v1/events` | Bearer admin token | Latest 100 events with state history |
| `GET /`, `GET /console` | Open / token in UI | Rider web app and operations console |

Example requests (illustrative placeholders):

```bash
# Health check
curl http://127.0.0.1:8000/api/v1/health

# Rider nearby query (position is used in memory only, never stored)
curl -X POST http://127.0.0.1:8000/api/v1/events/nearby \
  -H "Content-Type: application/json" \
  -d '{"latitude":22.5780,"longitude":88.3639,"accuracy_m":8,"heading_deg":180,"speed_mps":14}'

# Operations console node list
curl http://127.0.0.1:8000/api/v1/nodes \
  -H "Authorization: Bearer <admin-token>"
```

---

## 18. Current Implementation Status

| Phase / Component | Status |
| :--- | :--- |
| Camera reader, bounded queue, health checks, URL redaction | Implemented; tested on drawn and real recorded video, and for a few minutes with a real phone |
| Visibility analyser & reference calibration | Implemented; **accuracy unmeasured** on real fog/weather |
| YOLOX-nano obstruction detection & stationary tracking | Implemented; **accuracy unmeasured** on real road footage |
| Event ledger, offline retry queue & heartbeat publisher | Implemented; unit-tested with fakes |
| FastAPI backend, auth & rate limiting | Implemented; API-tested via `TestClient` |
| SQLite and PostgreSQL/PostGIS storage | Implemented; tested on a laptop only |
| Direction-aware matching (straight-line, no road map) | Implemented; unit-tested |
| Rider web app (`/`) & speech alerts | Implemented; tested in a desktop browser with a simulated ride; real phone GPS, voice and vibration **untested** |
| Admin website (`/admin`): demonstrations, upload, live camera | Implemented; tested in a desktop browser; live camera also with a real phone, without a confirmed hazard |
| Spoken warnings on the dashboard, English and Hindi | Implemented; tested in a desktop browser with a stand-in for the voice |
| "See the difference" (`/static/difference.html`) | Implemented; arithmetic with assumed values, unit-tested |
| Operations console (`/console`) | Implemented; tested in a desktop browser |
| Delivery through network, backend, database and GPS failures | Implemented; tested on a laptop with made-up input |
| End-to-end demo script (`scripts/run_demo.py`) | Implemented; laptop run logged 2026-12-22 (drawn clip) |
| Arduino UNO Q deployment | **Partly.** Short detection runs with recorded video; longer runs wait for a verified power supply |
| BMP280 and BH1750 readings | Read on the board and shown live on the dashboard |
| HTTPS deployment & reverse proxy | **Not implemented** |

---

## 19. Hardware Integration Requirements

The target roadside hardware platform is the **Arduino UNO Q (`ABX00162`)** paired with a USB UVC camera (via powered USB-C hub) or MIPI-CSI camera (via `JMEDIA` carrier), regulated power (USB-C 5 V / 3 A or fused 7–24 V DC on `VIN`), network backhaul (Wi-Fi 5 or USB 4G/LTE modem), and a weatherproof outdoor enclosure. **Only the board with both sensors has been bench-tested. Nothing is enclosed or mounted.** See [`docs/HARDWARE.md`](docs/HARDWARE.md) for verified specs, pin-safety warnings, and proposed BOM.

---

## 20. UNO Q Compatibility and Limitations

- The edge software uses standard Python 3.11 + `opencv-python-headless` + `numpy` + `psutil` with CPU ONNX inference, making it compatible in principle with Debian Linux on the Qualcomm QRB2210 MPU (2 GB or 4 GB variant).
- **Only short runs were measured on the UNO Q**, see [the report](testing/vision_board/VISION_ON_BOARD_REPORT.md). At 5 sampled frames/s, P95 processing time must remain comfortably below 200 ms. See [`docs/BENCHMARKS.md`](docs/BENCHMARKS.md) for laptop-only measurements.
- On the UNO Q, both I²C buses (`Wire` on `D20`/`D21` and `Wire1` on 3.3 V Qwiic) belong to the STM32U585 microcontroller, so Python on Linux cannot access sensors directly without a `Bridge` service.

---

## 21. BMP280 Integration Status

- **Software side (implemented):** `edge/avyukt_edge/sensors.py` (`SensorFile`) safely reads a JSON file referenced by `sensor_file` (`{"sensor_id", "temperature_c", "pressure_hpa", "timestamp"}`), validates staleness (`max_age_s=120`) and datasheet limits (`-40..85 °C`, `300..1100 hPa`), reports `OK`/`STALE`/`IMPLAUSIBLE`/`UNAVAILABLE` in heartbeats, and never blocks or crashes camera processing.
- **Hardware / firmware side (read on the board):** `mcu/avyukt-sensors` reads BMP280 and BH1750 and answers over the Arduino `Bridge`; see [`docs/MCU_INTEGRATION.md`](docs/MCU_INTEGRATION.md).
- **Scope:** BMP280 reports temperature and pressure only — **not humidity or visibility** — and is **never** used to decide a hazard.

---

## 22. Security and Privacy

- **Secrets:** No real credentials are committed. Node keys and the admin token must be ≥ 16 chars and distinct, validated at startup using constant-time comparison.
- **Transport:** Backend speaks plain HTTP; **HTTPS via a reverse proxy is required** outside a private test network.
- **Rate limits & headers:** Sliding-window limits (`120 req/min` per node, `600 req/min` per rider IP — behind a reverse proxy forward client IPs carefully), 16 KB POST body limit (500 MB for the operator's video upload), CSP/`nosniff`/`no-referrer`/`no-store`.
- **Privacy:** Rider positions are sent via `POST` (not URLs), never echoed in validation errors, and never stored. Events expire and are deleted after 7 days. Motorcycle events lose their link to the motorcycle in the database after 24 hours. The edge node does not store video. The admin website keeps one uploaded video on the laptop until the next one, and the live picture only while the phone is connected. Camera URLs are redacted in logs.

---

## 23. Known Limitations

- **Unknown real-world accuracy:** No labelled Indian road footage exists yet; no precision, recall, or false-alarm figures can be claimed.
- **Relative visibility only:** Cannot estimate visibility distance in metres; night scenes, rapid onset fog, rain/dust/haze, and blur can degrade or return `UNKNOWN`.
- **Limited obstruction classes:** `YOLOX-nano` (COCO) detects people, animals, and vehicles only — **not rocks, fallen trees, potholes, or debris**. Queues (≥ 3 stopped vehicles) are suppressed; 1–2 vehicles at a red light can trigger.
- **No road map matching:** Straight-line distance and heading cannot distinguish parallel roads, flyovers, or sharp bends.
- **Motorcycle camera:** hazards were confirmed only on simulated rides. One real ride video gave none. Accuracy on real roads is unknown. See [docs/VISION_EVALUATION.md](docs/VISION_EVALUATION.md).
- **Browser rider app constraints:** Mobile browsers pause background tabs; screen must stay on.
- **Security:** open findings are listed in [`docs/PHASE_7_SECURITY_AUDIT.md`](docs/PHASE_7_SECURITY_AUDIT.md). Not ready for the internet.
- **Full details:** Read [`docs/SAFETY_AND_LIMITATIONS.md`](docs/SAFETY_AND_LIMITATIONS.md).

---

## 24. Roadmap

1. Record clear + hazard footage from the mounted angle.
2. Deploy and benchmark the edge pipeline on physical Arduino UNO Q hardware (latency, CPU, memory, thermal soak ≥ 30 min).
3. Build a labelled evaluation dataset (separating tuning and held-out test clips) and report real precision/recall/false-alarm rates.
4. Show the BMP280 and BH1750 readings on the running dashboard (optional context).
5. Put the backend behind HTTPS and test the rider web app on a real phone (on foot first).
6. Evaluate map-matched road geometry, additional hazard classes, and native mobile background alerts.

---

## 25. Contribution Guidelines

1. Keep changes minimal and strictly scoped; run `pytest` and `node --test` before opening a PR.
2. Never commit secrets, `.env` files, API keys, local databases, personal data, or raw identifiable road footage.
3. Never invent metrics, accuracy figures, or hardware test claims; clearly label unverified items as **NOT TESTED** or **Planned**.
4. Update matching `docs/` pages (and `docs/diagrams/` + `docs/images/` when architecture changes).

---

## 26. License and Third-Party Attribution

- **Project license:** **TBD — no `LICENSE` file exists in this repository yet.** Do not assume reuse rights until the repository owner adds one.
- **External assets (not committed):**
  - `yolox_nano.onnx` and `samples/dog.jpg` from [Megvii-BaseDetection/YOLOX](https://github.com/Megvii-BaseDetection/YOLOX) (**Apache License 2.0**).
- **Hardware & statistical references:**
  - Arduino UNO Q (`ABX00162`) specs and user manual: [docs.arduino.cc/hardware/uno-q](https://docs.arduino.cc/hardware/uno-q/)
  - Road-accident statistics: Ministry of Road Transport and Highways (MoRTH), *Road Accidents in India* (2022–2023).

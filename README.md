<div align="center">

# AVYUKT

### *One Network. Every Road. Safer Journeys.*

**A cooperative road-hazard detection and early-warning network architecture for Indian roads.**

![Status: Design Phase](https://img.shields.io/badge/status-design--phase%20%2F%20proposed-amber?style=for-the-badge)
![Hardware: Arduino UNO Q](https://img.shields.io/badge/reference%20board-Arduino%20UNO%20Q%20(ABX00162)-008184?style=for-the-badge&logo=arduino&logoColor=white)
![License: TBD](https://img.shields.io/badge/license-TBD%20(not%20yet%20selected)-lightgrey?style=for-the-badge)

> **Repository Status Notice:** `https://github.com/SUBHA22-CODER/AVYUKT.git` currently contains **architecture, hardware reference, and design documentation only** — **no application source code, firmware, trained models, database migrations, APIs, or mobile app code have been pushed yet**. Every unbuilt component is explicitly labeled **Proposed**, **Planned**, or **TBD**.
>
> **Safety Disclaimer:** *No AVYUKT alert does not mean a road is safe.* AVYUKT is designed as an advisory early-warning layer and **cannot guarantee** hazard detection or accident prevention.

</div>

---

## Table of Contents

1. [Overview & Introduction](#1-overview--introduction)
2. [The Real-World Road-Safety Problem](#2-the-real-world-road-safety-problem)
3. [Why AVYUKT Is Needed](#3-why-avyukt-is-needed)
4. [Existing Approaches & the Specific Gap](#4-existing-approaches--the-specific-gap)
5. [Proposed Solution](#5-proposed-solution)
6. [Three Core Capabilities](#6-three-core-capabilities)
7. [Complete System Architecture](#7-complete-system-architecture)
8. [Hardware Architecture](#8-hardware-architecture)
9. [Circuit Diagram & Wiring Explanation](#9-circuit-diagram--wiring-explanation)
10. [Software Architecture](#10-software-architecture)
11. [End-to-End Data Flow](#11-end-to-end-data-flow)
12. [Hazard Event Lifecycle](#12-hazard-event-lifecycle)
13. [Event Communication & Data Schema](#13-event-communication--data-schema)
14. [Repository Structure](#14-repository-structure)
15. [Technology Stack](#15-technology-stack)
16. [Hardware Requirements & Proposed BOM](#16-hardware-requirements--proposed-bom)
17. [Installation & Setup](#17-installation--setup)
18. [How to Run the Project](#18-how-to-run-the-project)
19. [Testing & Evaluation Plan](#19-testing--evaluation-plan)
20. [Failure Handling & Limitations](#20-failure-handling--limitations)
21. [Security & Privacy](#21-security--privacy)
22. [Development Roadmap](#22-development-roadmap)
23. [Contribution Guidelines](#23-contribution-guidelines)
24. [License & Acknowledgements](#24-license--acknowledgements)

---

## 1. Overview & Introduction

**AVYUKT** is a proposed cooperative road-hazard detection and early-warning network designed specifically for Indian road conditions. Its core principle is straightforward: **a hazard observed at one roadside point should become timely, relevant information for road users approaching that segment — before they arrive inside the danger zone.**

Rather than requiring in-vehicle V2X hardware across India's diverse, legacy fleet, AVYUKT proposes pairing roadside camera observation nodes (anchored on the **Arduino UNO Q (`ABX00162`)** dual-brain edge board) with a direction-aware backend and rider warning surfaces.

**What this README documents today:**
- **Verified:** Official Arduino UNO Q (`ABX00162`) hardware specifications, voltage domains, headers, and published Indian road-accident statistics (MoRTH 2022–2023).
- **Proposed / Planned:** All software modules, computer vision pipelines, network protocols, event schemas, backend services, mobile warnings, public map UI, and unfinalized external hardware selections (camera, power supply, cellular modem, optional sensors).
- **Not Present in Repo:** Source code, firmware sketches, trained models, test suites, screenshots, and bench measurements.

---

## 2. The Real-World Road-Safety Problem

Published figures from the Ministry of Road Transport and Highways (MoRTH) *Road Accidents in India* reports illustrate the scale of road trauma in India:

| Metric | 2022 | 2023 |
| :--- | ---: | ---: |
| Total reported road accidents | 4,61,312 | 4,80,583 |
| Total fatalities | 1,68,491 | 1,72,890 |
| Total injuries | 4,43,366 | 4,62,825 |
| Accidents in foggy / misty weather *(MoRTH/PIB)* | ~34,262 | *(verify in full 2023 table)* |

Two recurring real-world hazard patterns compound risk on Indian highways, expressways, and arterial roads:
- **Deteriorating visibility:** Dense winter fog across northern/central corridors, heavy monsoon rain, dust, smoke, and night glare abruptly compress human stopping sight distance.
- **Stationary lane obstructions:** Stalled, unlit, or improperly parked heavy commercial vehicles, breakdowns, or debris occupying active travel lanes — frequently contributing to severe rear-end (*"hit from back"*) collisions and multi-vehicle pile-ups.

---

## 3. Why AVYUKT Is Needed

When visibility falls rapidly or a heavy vehicle stalls inside a travel lane, drivers and two-wheeler riders often have **no automated advance notice** beyond line of sight. Static warning boards cannot adapt to sudden fog banks or a breakdown that occurred minutes ago.

AVYUKT aims to close the gap between **automated local observation** and **timely, lane-direction-specific advance warning** — focusing on high-risk road segments without waiting for full fleet replacement with factory V2X radios.

---

## 4. Existing Approaches & the Specific Gap

Comparable road-safety and hazard-warning systems **already exist** globally and in India. AVYUKT does not claim to be the first hazard-alert concept; it targets a specific operational gap:

| Approach | Examples | Strengths | Operational Gap AVYUKT Targets |
| :--- | :--- | :--- | :--- |
| **Crowdsourced navigation** | Waze, Google Maps | Broad smartphone reach, no roadside hardware | Depends on human reporting; can lag during sudden fog walls or on low-traffic night stretches with unlit stalled vehicles |
| **Telecom & highway-authority alerts** | NHAI telecom-based fog/hazard alerts, *Rajmargyatra* app, 1033 helpline, VMS boards | Wide coverage via existing 4G/5G networks; institutional backing | Often zone- or corridor-level advisories rather than continuous lane-level stationary obstruction detection at specific camera sites |
| **Dedicated V2X / C-ITS** | EU C-ITS / DENM, US USDOT CV Pilots, Japan VICS / ITS Spot, India draft V2V frameworks (e.g., AIS-230 context) | Low-latency direct vehicle/infrastructure messaging | Requires on-board units (OBUs) inside vehicles; near-term retrofit across legacy cars, trucks, auto-rickshaws, and two-wheelers is slow |
| **AVYUKT *(Proposed)*** | Roadside edge-vision node + direction-aware cooperative alerts | Automated camera observation, no driver reporting needed, no vehicle OBU required | Targets automated visibility + stationary-obstruction events pushed to approaching smartphone users with strict TTL expiry *(unproven until built & field-tested)* |

---

## 5. Proposed Solution

AVYUKT connects four logical layers into a single cooperative loop *(all software layers are currently **Proposed / Not Yet Implemented**)*:

1. **Roadside Observation Node:** An Arduino UNO Q (`ABX00162`) paired with a roadside camera (interface TBD: USB UVC or MIPI-CSI via carrier) observes a calibrated road segment continuously.
2. **Edge Screening & Temporal Confirmation:** Frame quality checks, visibility estimation, and stationary-obstruction tracking run locally on the Debian Linux MPU; transient false cues are suppressed before emitting an event.
3. **Direction-Aware Backend:** Validates node identity and event schema, enforces mandatory expiry (`expires_at`), deduplicates active hazards, and matches only road users approaching along the affected direction.
4. **Rider Warning & Public Map:** Delivers concise, time-bounded warnings to approaching mobile users and renders active/degraded status on a read-only public hazard map.

---

## 6. Three Core Capabilities

| # | Capability | Goal *(Proposed)* | Implementation Status |
| :---: | :--- | :--- | :--- |
| **1** | **Visibility Intelligence** | Detect and classify deteriorating road visibility (fog, mist, heavy rain, smoke, haze, dust) and expose degraded-confidence state when optics are impaired | **Planned** (algorithm/model TBD; no metrics yet) |
| **2** | **Stationary Lane Obstruction Detection** | Identify vehicles or obstructions that remain stationary inside a calibrated travel lane beyond a minimum dwell duration | **Planned** (detector/tracker TBD; no metrics yet) |
| **3** | **Cooperative, Direction-Aware Rider Warnings** | Deliver fresh, geographically relevant alerts only to road users approaching the affected road segment and carriageway, expiring stale alerts automatically | **Planned** (backend/app TBD; not implemented) |

---

## 7. Complete System Architecture

![AVYUKT Proposed System Architecture](docs/images/system-architecture.png)

*Editable Mermaid source:* [`docs/diagrams/system-architecture.mmd`](docs/diagrams/system-architecture.mmd) · *Deep dive:* [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md)

The system separates **edge vision compute** (`Qualcomm Dragonwing QRB2210` MPU running Debian Linux), **real-time health/status handling** (`STM32U585` MCU running Zephyr OS / Arduino sketches via `Bridge RPC`), **encrypted network transport** (Wi-Fi 5 onboard or external cellular backhaul TBD), and **geospatial direction-aware fan-out** in the backend.

---

## 8. Hardware Architecture

![AVYUKT Hardware Block Diagram](docs/images/hardware-block.png)

*Editable Mermaid source:* [`docs/diagrams/hardware-block.mmd`](docs/diagrams/hardware-block.mmd) · *Full hardware reference:* [`docs/HARDWARE.md`](docs/HARDWARE.md)

### Verified Reference Board — Arduino UNO Q (`SKU: ABX00162`)

Specifications verified against [official Arduino UNO Q documentation](https://docs.arduino.cc/hardware/uno-q/) and the [`ABX00162` datasheet](https://docs.arduino.cc/resources/datasheets/ABX00162-datasheet.pdf):

| Subsystem | Official Specification |
| :--- | :--- |
| **MPU** | Qualcomm® Dragonwing™ QRB2210 — Quad-core Arm® Cortex®-A53 @ 2.0 GHz |
| **GPU / ISP** | Adreno™ 702 GPU @ 845 MHz; dual ISPs (up to 25 MP @ 30 fps) |
| **MCU** | STMicroelectronics STM32U585 — Cortex®-M33 @ 160 MHz (2 MB Flash, 786 KB SRAM) |
| **RAM / Storage** | 2 GB LPDDR4 + 16 GB eMMC **or** 4 GB LPDDR4 + 32 GB eMMC *(variant TBD)* |
| **OS** | Debian Linux (MPU, Docker/Compose supported) · Zephyr OS / Arduino sketches (MCU) |
| **Inter-Processor Link** | Arduino **Bridge RPC** (IPC) |
| **Wireless** | Dual-band Wi-Fi® 5 (2.4/5 GHz) + Bluetooth® 5.1 (`WCBN3536A`) |
| **USB-C®** | USB Host/Device, 5 V / 3 A PD input contract *(does not negotiate 9/12/20 V)*, DisplayPort out via dongle |
| **Power Inputs** | `USB-C VBUS` (5 V / 3 A max) or `VIN` (7 V – 24 V DC → onboard buck → Diode-OR onto `5V_SYS`) |
| **Onboard UI** | 4× RGB LEDs, 8×13 blue LED matrix, 1× user push-button |

---

## 9. Circuit Diagram & Wiring Explanation

![AVYUKT Proposed Hardware and Wiring Schematic](docs/images/circuit-wiring.png)

*Editable vector schematic:* [`docs/diagrams/circuit-wiring.svg`](docs/diagrams/circuit-wiring.svg) · *Safety details:* [`docs/HARDWARE.md`](docs/HARDWARE.md)

### Camera Interface Note (No Fake GPIO Wiring)
- **Preferred Option (Proposed / TBD):** A **USB UVC camera** connects to the UNO Q **`USB-C®` Host port** through a **powered USB-C hub** (differential USB data + 5 V `VBUS` + `GND`) and is accessed by Debian Linux (`V4L2`, `/dev/video*`). It is **not** wired to GPIO pins.
- **Alternative Option (Unfinalized):** A **MIPI-CSI camera** requires the bottom **`JMEDIA`** high-speed header (1.8 V MPU domain) via a compatible adapter/carrier (such as the UNO Media Carrier).

### Verified Pin-Mapping Summary

| Connector | Voltage Domain | Key Pins / Signals | Proposed AVYUKT Role | Status |
| :--- | :--- | :--- | :--- | :--- |
| **`USB-C®`** | 5 V / 3 A PD + USB Host | `VBUS`, `GND`, USB differential data | Primary USB UVC camera hub &/or bench power | **Proposed (TBD)** |
| **`VIN`** | 7 V – 24 V DC | `VIN`, `GND` *(with external fuse + TVS recommended)* | Field DC input → onboard buck → `5V_SYS` | **Proposed (TBD)** |
| **`QWIIC1`** | **3.3 V** (`I2C4`) | `1: GND`, `2: 3.3V`, `3: SDA (PD13)`, `4: SCL (PD12)` | Optional environmental / visibility / RTC sensor | **Optional / TBD** |
| **`JDIGITAL`** | **3.3 V** MCU logic | `D0 (PB7 RX)`, `D1 (PB6 TX)`; `D3` *NOT 5 V-tolerant* | Optional 3.3 V UART GNSS or cellular modem | **Optional / TBD** |
| **`JANALOG`** | **3.3 V** MCU logic | `A0 (PA4)` & `A1 (PA5)` *NOT 5 V-tolerant* | Unused / reserved | **Unused** |
| **`JSPI`** | **3.3 V** (`SPI2`) | `MISO (PC2)`, `MOSI (PC3)`, `SCK (PD1)`, `5V_SYS`, `MCU_RST`, `GND` | Shared with `JDIGITAL` SPI2 — unused | **Unused** |
| **`JMEDIA`** | **1.8 V** MPU (bottom) | MIPI-CSI / MIPI-DSI *(exact pins per `ABX00162` datasheet)* | Alternative CSI camera via carrier board | **Unfinalized** |
| **`JMISC`** | Mixed **1.8 V / 3.3 V** | MCU `PSSI`, `SDMMC1`, `TRACE`, audio, power rails | Not used in baseline proposal | **Unused** |
| **`JCTL`** | **1.8 V ONLY** MPU | `1: GND`, `2: SE4_UART_TX` *(debug console)* | **1.8 V serial adapter only — never 3.3 V/5 V!** | **Debug Only** |

> **All external connections above are unverified on bench.** No PCB or finalized BOM exists yet.

---

## 10. Software Architecture

![AVYUKT Proposed Software Component Architecture](docs/images/software-architecture.png)

*Editable Mermaid source:* [`docs/diagrams/software-architecture.mmd`](docs/diagrams/software-architecture.mmd)

- **Edge MPU (Debian Linux):** Video capture adapter → frame quality gate → visibility analyzer → stationary obstruction tracker → temporal confirmation engine → event serializer/signer → bounded local retry queue → TLS transport client.
- **Edge MCU (Zephyr / Arduino):** `Bridge RPC` server, heartbeat/fault monitor, onboard `8×13` LED matrix / RGB status driver, optional `QWIIC1` sensor reader.
- **Backend Platform *(Stack TBD)*:** Authenticated ingestion gateway, event validator & deduplicator, geospatial event store, node health monitor, direction-aware matcher, TTL expiry worker, alert dispatcher, read-only public map API.
- **Client Surfaces *(Stack TBD)*:** Rider mobile app (approaching-hazard warnings) and public hazard map web UI.

---

## 11. End-to-End Data Flow

![AVYUKT Proposed End-to-End Data Flow](docs/images/data-flow.png)

*Editable Mermaid source:* [`docs/diagrams/data-flow.mmd`](docs/diagrams/data-flow.mmd)

Step-by-step operational scenario:
1. A roadside camera observes a calibrated road segment with known coordinates and travel direction.
2. Incoming frames pass a quality gate rejecting corrupt, frozen, occluded, or severely glared inputs.
3. Proposed CV modules assess visibility cues and detect potential stationary lane obstructions.
4. Multi-frame temporal confirmation and minimum dwell-time checks suppress transient false alarms.
5. A structured JSON event is generated with location, lane bearing, confidence, observation timestamp, and expiry (`expires_at`).
6. The backend authenticates the node, validates schema/clock skew, and deduplicates overlapping alerts.
7. Geospatial and direction-aware matching identifies approaching road users inside the upstream corridor matching the hazard bearing (skipping opposite-carriageway traffic).
8. Relevant riders receive a concise warning with hazard type, approximate distance, freshness, and confidence.
9. Subsequent clear frames resolve the event — or missing refreshes automatically expire it once `expires_at` passes.

---

## 12. Hazard Event Lifecycle

![AVYUKT Proposed Hazard Event Lifecycle](docs/images/event-lifecycle.png)

*Editable Mermaid source:* [`docs/diagrams/event-lifecycle.mmd`](docs/diagrams/event-lifecycle.mmd)

Every event follows an explicit state machine: `Candidate` → `Confirming` → `Active` (with optional `Corroborated` state if adjacent nodes confirm) → `Resolved` or `Expired` → `Archived`. If a node loses its heartbeat or suffers a camera fault while an event is active, the event transitions to `StaleUnknown` rather than silently reporting the road as clear.

---

## 13. Event Communication & Data Schema

![AVYUKT Proposed Network Communication Sequence](docs/images/network-communication.png)

*Editable Mermaid source:* [`docs/diagrams/network-communication.mmd`](docs/diagrams/network-communication.mmd)

Draft event schema (`v0.1-draft` — **illustrative placeholder, not live telemetry**):

```json
{
  "schema_version": "0.1-draft",
  "event_id": "0194f000-0000-7000-8000-000000000000",
  "node_id": "avyukt-node-placeholder-001",
  "event_type": "stationary_obstruction",
  "sub_type": "stalled_vehicle",
  "severity": "high",
  "location": {
    "lat": 0.0,
    "lon": 0.0,
    "coordinate_source": "static_calibrated_node",
    "lane_id": "lane_2_outbound",
    "road_heading_deg": 90.0,
    "heading_tolerance_deg": 35.0,
    "position_uncertainty_m": 10.0
  },
  "visibility": {
    "level": "normal",
    "estimated_range_m": null
  },
  "confidence": 0.0,
  "confirmation": {
    "frames_confirmed": 0,
    "dwell_duration_s": 0
  },
  "observed_at": "2026-01-01T00:00:00Z",
  "emitted_at": "2026-01-01T00:00:01Z",
  "expires_at": "2026-01-01T00:02:00Z",
  "status": "active",
  "delayed_delivery": false,
  "frame_health": {
    "quality_ok": true,
    "occlusion_suspected": false
  }
}
```

See [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md#6-network-communication--draft-event-schema) for validation and expiry rules.

---

## 14. Repository Structure

Actual contents of this repository right now:

```text
AVYUKT/
├── README.md                                # Project overview, architecture, hardware & roadmap
└── docs/
    ├── ARCHITECTURE.md                      # Detailed proposed system, software, schema & failure handling
    ├── HARDWARE.md                          # Verified Arduino UNO Q specs, pin map, safety & proposed BOM
    ├── diagrams/                            # Editable diagram sources
    │   ├── system-architecture.mmd
    │   ├── data-flow.mmd
    │   ├── hardware-block.mmd
    │   ├── software-architecture.mmd
    │   ├── event-lifecycle.mmd
    │   ├── network-communication.mmd
    │   └── circuit-wiring.svg
    └── images/                              # Rendered PNG images used by Markdown docs
        ├── system-architecture.png
        ├── data-flow.png
        ├── hardware-block.png
        ├── software-architecture.png
        ├── event-lifecycle.png
        ├── network-communication.png
        └── circuit-wiring.png
```

No `src/`, `firmware/`, `backend/`, `mobile/`, `models/`, or `tests/` directories exist yet.

---

## 15. Technology Stack

Only the **Arduino UNO Q (`ABX00162`)** reference platform and its onboard software capabilities are confirmed. All AVYUKT application-layer technologies remain **TBD**:

| Layer | Technology / Component | Status |
| :--- | :--- | :--- |
| Edge Hardware | Arduino UNO Q (`QRB2210` + `STM32U585`) | **Selected (reference)** |
| Edge OS | Debian Linux (MPU) · Zephyr OS / Arduino sketches (MCU) · `Bridge RPC` | **Provided by board** |
| Camera Capture | USB UVC (`V4L2`) *or* MIPI-CSI (`libcamera` via `JMEDIA` carrier) | **TBD** |
| Computer Vision | Visibility estimator + object detector/tracker | **TBD (no model committed)** |
| Network Transport | Onboard Wi-Fi 5 or USB 4G/LTE modem; HTTPS/REST or MQTT over TLS | **TBD** |
| Backend & Database | Ingestion API + geospatial store + TTL worker | **TBD** |
| Rider Mobile App | Native / cross-platform / PWA | **TBD** |
| Public Hazard Map | Web mapping frontend | **TBD** |

*(No badges are shown for unchosen frameworks, databases, or cloud vendors.)*

---

## 16. Hardware Requirements & Proposed BOM

No finalized BOM or field enclosure design is committed yet. Summary:

- **Reference board (selected):** Arduino UNO Q (`ABX00162`, 2/16 GB or 4/32 GB variant TBD)
- **Camera (TBD):** USB UVC camera *or* MIPI-CSI module + UNO Media Carrier
- **USB expansion (proposed):** Powered USB-C hub (PD pass-through + external 5 V supply)
- **Power (TBD):** Bench 5 V/3 A USB-C PD *or* field 7–24 V DC regulated supply + inline fuse & polarity/TVS protection
- **Backhaul (TBD):** Onboard Wi-Fi 5 *or* external USB 4G/LTE modem + SIM
- **Optional (TBD):** `QWIIC1` environmental/visibility/RTC sensor, GNSS module
- **Mechanical (TBD):** Weatherproof enclosure (target IP65+), optical window, sunhood, desiccant, UV-rated cabling

See the full BOM table and environmental considerations in [`docs/HARDWARE.md`](docs/HARDWARE.md#6-proposed-bill-of-materials-bom).

---

## 17. Installation & Setup

> **Not Applicable Yet — No Code in Repository.**
> Because no application source code, dependency manifests (`requirements.txt`, `package.json`, `pyproject.toml`), firmware sketches, or Dockerfiles have been pushed yet, there are no build or install commands to execute.

To clone the current documentation repository:

```bash
git clone https://github.com/SUBHA22-CODER/AVYUKT.git
cd AVYUKT
```

*(Install and environment setup instructions will be added alongside the first executable edge, backend, and client commits.)*

---

## 18. How to Run the Project

> **Not Yet Runnable.** There are currently no runnable edge binaries, API servers, Docker stacks, mobile apps, or simulation scripts in this repository.

When implementation begins, expected local run targets (per architecture) will include:
1. Edge video-pipeline prototype (recorded video replay first, then live camera on Arduino UNO Q).
2. Backend ingestion API + geospatial matcher + TTL expiry worker.
3. Rider alert client and read-only public hazard map.

---

## 19. Testing & Evaluation Plan

> **NOT VERIFIED:** No automated tests, field trials, latency benchmarks, or model accuracy measurements have been run. Zero test metrics are reported.

Planned evaluation categories before any pilot claim:
- **Unit & contract tests:** Event schema validation, expiry bounds, clock-skew rejection, deduplication keys, direction-bearing math.
- **Vision evaluation:** Held-out Indian road footage spanning clear day, dusk/night headlight glare, dense fog, monsoon rain, dust, and stationary vs slow-moving traffic (reporting false positives per hour and missed detections).
- **Hardware soak tests:** Multi-hour power draw, thermal throttling, USB camera reconnect, and offline ring-buffer recovery on physical Arduino UNO Q hardware.
- **End-to-end latency & alert relevance:** Measure camera-to-rider alert latency and verify opposite-carriageway suppression with controlled GPS jitter.

---

## 20. Failure Handling & Limitations

| Scenario | Planned Mitigation | Honest Limitation |
| :--- | :--- | :--- |
| **Stale events** | Mandatory `expires_at` TTL + expiry sweep worker | Brief lag possible between real clearance and sweep |
| **Duplicate alerts** | Deduplication key + client cooldown/coalescing | Multi-node overlap clustering still TBD |
| **Wrong road direction** | Compare rider bearing vs calibrated `road_heading_deg` | Flyovers and parallel service roads may overlap |
| **Poor GPS accuracy** | Check `accuracy_m` before suppressing/targeting | Urban canyons and dense foliage degrade phone GPS |
| **Network outage** | Bounded local eMMC retry queue; drop expired events | Offline nodes cannot warn riders until link returns |
| **Camera failure / occlusion** | Frozen/dark/blur frame gate emits `node_health_degraded` | Rain droplets, mud, or tampering blind RGB optics |
| **Dense fog / severe glare** | Low-visibility & reduced-confidence flag | Optical-only cameras lose object range in zero visibility |
| **No alert shown** | UI must communicate coverage/freshness state | **No AVYUKT alert does NOT mean a road is safe** |

---

## 21. Security & Privacy

Planned controls (not yet implemented):
- TLS 1.2+ transport for node uploads and client delivery (evaluate mTLS / device certs per node).
- Unique revocable per-node credentials; **no secrets, API keys, or tokens committed to Git**.
- Strict ingestion schema validation, rate limiting, and timestamp/replay bounds.
- **Privacy by minimization:** Roadside nodes process video locally and emit structured hazard metadata only (no continuous raw video, faces, or license plates stored or transmitted). Proposed rider location/heading sharing is opt-in, coarse, and ephemeral.

---

## 22. Development Roadmap

- [x] **Phase 0 — Design & Documentation:** Repository architecture, verified Arduino UNO Q hardware reference, editable Mermaid/SVG diagrams, draft event schema, and honesty/safety boundaries.
- [ ] **Phase 1 — Hardware Bench Bring-Up:** Acquire Arduino UNO Q + chosen camera/hub/supply; verify `V4L2`/`libcamera`, power draw, thermal envelope, and `Bridge RPC` heartbeat.
- [ ] **Phase 2 — Edge CV Prototype:** Replay recorded footage, build frame-quality gate, baseline visibility classifier, stationary-obstruction tracker, and temporal confirmation.
- [ ] **Phase 3 — Backend & Event Lifecycle:** Implement ingestion API, schema validation, node auth, geospatial store, TTL expiry, and direction-aware matching with tests.
- [ ] **Phase 4 — Rider App & Public Map:** Build minimal alert surface, opt-in heading/location matching, freshness indicators, and read-only hazard map.
- [ ] **Phase 5 — Controlled Evaluation:** Measure precision/recall, false-positive rate, latency, failure recovery, and weatherproofing before any roadside pilot.

---

## 23. Contribution Guidelines

Contributions are welcome once the initial codebase lands (and documentation PRs are welcome now):
1. Keep changes minimal and scoped; do not invent unverified benchmarks, pin numbers, or hardware claims.
2. Clearly label any proposed design as **Proposed / TBD** until verified by code, tests, or bench measurements.
3. Update matching diagram sources under `docs/diagrams/` alongside rendered PNGs under `docs/images/`.
4. Never commit API keys, credentials, Wi-Fi passwords, or raw identifiable road video.

---

## 24. License & Acknowledgements

- **License:** **TBD — No `LICENSE` file exists in this repository yet.** Do not assume permissive or copyleft reuse rights until the repository owner adds a license.
- **Acknowledgements:**
  - Hardware specifications referenced from official [Arduino UNO Q documentation](https://docs.arduino.cc/hardware/uno-q/) and the [`ABX00162` datasheet](https://docs.arduino.cc/resources/datasheets/ABX00162-datasheet.pdf).
  - Road-accident statistics referenced from published Ministry of Road Transport and Highways (MoRTH) *Road Accidents in India* (2022–2023) summaries via PIB/MoRTH.
  - Comparable system context references public documentation for NHAI fog-safety/telecom initiatives, EU C-ITS/DENM, USDOT CV Pilots, Japan VICS/ITS Spot, and crowdsourced navigation platforms.

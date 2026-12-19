# AVYUKT — System & Software Architecture

> **Status: Design-Phase / Proposed Architecture**
> As of this revision, `https://github.com/SUBHA22-CODER/AVYUKT.git` contains **no application source code, firmware, trained models, database migrations, or deployed services**. Every software component, protocol, schema, and matching rule below is **proposed** and subject to revision during prototyping.
>
> **Safety Notice:** *No AVYUKT alert does not mean a road is safe.* AVYUKT is an advisory early-warning concept and cannot guarantee hazard detection or accident prevention.

---

## 1. Architectural Principles

1. **Cooperative over siloed:** An observation at one roadside node should inform approaching road users ahead of the hazard, rather than remaining isolated at the camera site.
2. **Temporal confirmation before alerting:** Single-frame detections are never emitted directly as rider alerts. Persistence across multiple frames and validity checks reduce false positives.
3. **Direction-aware relevance:** Alerts are scoped to road users traveling *toward* the hazard on the affected carriageway, avoiding alert fatigue for opposite-direction or distant traffic.
4. **Freshness and fail-safe expiry:** Every hazard event carries an explicit observation timestamp and expiry (`expires_at`). Silence is never treated as "verified safe."
5. **Edge-first resilience:** Roadside nodes continue validating frames and buffering events locally during transient connectivity drops, dropping expired items upon reconnect rather than replaying stale danger alerts.
6. **Hardware truth:** Edge processing is anchored on the dual-brain **Arduino UNO Q (`ABX00162`)** architecture; camera input uses native USB-C UVC or carrier-mounted MIPI-CSI rather than raw GPIO wiring.

---

## 2. Overall System Architecture

![AVYUKT Proposed System Architecture](./images/system-architecture.png)

*Editable source:* [`docs/diagrams/system-architecture.mmd`](./diagrams/system-architecture.mmd)

### Logical Layers

| Layer | Responsibility | Status |
| :--- | :--- | :--- |
| **Roadside Observation Node** | Captures video, validates frames, analyzes visibility and stationary obstructions, confirms persistence, and emits signed events | Proposed (`Arduino UNO Q` selected as reference board; camera/enclosure TBD) |
| **Dual-Brain IPC (`Bridge RPC`)** | Coordinates Linux MPU vision pipeline with STM32 MCU watchdog, onboard LED status matrix, and optional 3.3 V sensors | Board capability verified; AVYUKT protocol not implemented |
| **Network Transport** | Encrypted event upload, heartbeats, and retry flushing (onboard Wi-Fi 5 or external cellular backhaul) | Proposed (protocol & cellular carrier TBD) |
| **Backend Platform** | Authenticates nodes, validates schemas, deduplicates events, manages TTL expiry, matches approaching riders, serves map read API | Proposed (framework & database TBD) |
| **Rider Mobile App** | Receives targeted warnings for approaching hazards; optionally shares coarse, ephemeral position and heading | Proposed (mobile framework TBD) |
| **Public Hazard Map** | Read-only visualization of active, corroborated, and recently expired/degraded hazard segments | Proposed (web mapping stack TBD) |

---

## 3. End-to-End Operational Walkthrough (Steps 1–9)

![AVYUKT Proposed End-to-End Data Flow](./images/data-flow.png)

*Editable source:* [`docs/diagrams/data-flow.mmd`](./diagrams/data-flow.mmd)

1. **Roadside camera observes a road:** A fixed roadside camera (USB UVC via USB-C Host, or MIPI-CSI via `JMEDIA` carrier — final selection TBD) streams video covering a calibrated road segment with known coordinates (`lat`, `lon`) and travel bearing (`heading_deg`).
2. **Frame capture & validation:** The Debian Linux MPU (`Qualcomm Dragonwing QRB2210`) decodes each frame and rejects unusable inputs — corrupt buffers, frozen video feeds, severe lens occlusion, extreme night glare, or excessive blur — before running inference.
3. **Visibility & obstruction analysis (Proposed):**
   - **Visibility Intelligence** estimates deteriorating visibility (fog, mist, heavy rain, smoke, dust, or haze) using image/contrast/attenuation cues (and optional external environmental sensor fusion if added later).
   - **Stationary Lane Obstruction Detection** identifies candidate vehicles, debris, or obstructions occupying a calibrated lane region with near-zero displacement over time.
   - *Model selection, thresholds, latency, and accuracy are TBD — no benchmarks exist yet.*
4. **Temporal confirmation:** Candidate detections enter a debounce/persistence window. A hazard is promoted only after remaining consistent across multiple frames (and, for stationary obstructions, exceeding a configurable minimum dwell duration) while passing frame-quality checks.
5. **Structured event generation:** The node builds a versioned hazard event containing `event_id`, `node_id`, `type`, `severity`, `location` (`lat`, `lon`, `lane_id`), `heading_deg`, `confidence`, `observed_at`, `expires_at`, and `frame_health`.
6. **Backend validation & storage:** The ingestion gateway verifies node authentication, TLS transport, JSON schema conformance, clock skew bounds, and deduplication keys (`node_id + type + spatial bucket + active window`) before storing or refreshing the active record.
7. **Direction-aware matching:** The matching engine identifies approaching road users whose location falls inside the upstream approach corridor, whose heading aligns with the affected travel bearing (within a configurable angular tolerance), and whose GPS accuracy radius is reliable enough to make a directional decision.
8. **Timely rider warning:** Matching riders receive a concise, non-distracting warning indicating hazard category, approximate distance ahead, freshness, and confidence level. Opposite-carriageway riders outside the bearing tolerance are excluded.
9. **Expiry or resolution:** Subsequent frames either refresh the event (extending `expires_at`) or mark it `resolved` once the obstruction moves or visibility recovers. If no fresh observation arrives before `expires_at`, the backend automatically expires the event so riders never receive silently recycled stale hazards.

---

## 4. Software Component Architecture

![AVYUKT Proposed Software Component Architecture](./images/software-architecture.png)

*Editable source:* [`docs/diagrams/software-architecture.mmd`](./diagrams/software-architecture.mmd)

### Edge MPU Layer (Debian Linux on QRB2210 — Proposed)
- **Video Capture Adapter:** V4L2 (USB UVC) or libcamera (MIPI-CSI), depending on final camera choice.
- **Frame Quality Gate:** Detects dropped frames, black/overexposed images, frozen frame hashes, and low sharpness.
- **Visibility Analyzer:** Produces normalized visibility state/score and confidence (algorithm TBD).
- **Stationary Obstruction Tracker:** Lane ROI projection, object detection, multi-object tracking, and dwell-time calculation (model/tracker TBD).
- **Temporal Confirmation Engine:** Hysteresis state machine preventing flicker alerts.
- **Event Serializer & Signer:** Emits validated JSON events adhering to the draft schema below.
- **Local Store-and-Forward Queue:** Bounded ring buffer on onboard eMMC (`16/32 GB` depending on UNO Q variant); drops expired events before upload.
- **Transport Client:** HTTPS/REST or MQTT over TLS (final choice TBD) with exponential backoff and jitter.

### Edge MCU Layer (Zephyr / Arduino on STM32U585 — Proposed)
- **Bridge RPC Server:** Receives compact status/health summaries from the Linux MPU.
- **Heartbeat & Fault Monitor:** Monitors MPU responsiveness and triggers safe recovery/indication on stall.
- **Status Indicator Driver:** Drives onboard `8×13` blue LED matrix and `4×` RGB LEDs for field diagnostics.
- **Optional Sensor Reader:** Reads `QWIIC1` (`I2C4`, 3.3 V) environmental/visibility sensors *if* added to the final BOM.

### Backend & Client Layer (Proposed — Stack TBD)
No backend framework, database engine, push notification service, mobile framework, or map library has been selected in code yet. Candidates under evaluation include containerized REST/MQTT ingestion, a geospatially indexed datastore, WebSocket/SSE/push delivery, and web/mobile clients.

---

## 5. Hazard Event Lifecycle

![AVYUKT Proposed Hazard Event Lifecycle](./images/event-lifecycle.png)

*Editable source:* [`docs/diagrams/event-lifecycle.mmd`](./diagrams/event-lifecycle.mmd)

| State | Meaning | Transition Trigger |
| :--- | :--- | :--- |
| `Candidate` | Single-frame cue detected | Frame passes quality gate and produces detection |
| `Suppressed` | Filtered locally; no alert sent | Transient cue, failed frame check, or low confidence |
| `Confirming` | Persisting across consecutive frames | Repeat cue inside observation window |
| `Active` | Live hazard eligible for warnings | Temporal confirmation threshold met; refreshed while persisting |
| `Corroborated` | Higher-confidence active event | Confirmed by adjacent node or repeated multi-cycle verification (TBD) |
| `StaleUnknown` | Node heartbeat or camera lost during active hazard | Loss of liveness signal; displayed as degraded/unknown rather than safe |
| `Resolved` | Hazard cleared from observed lane/segment | Obstruction departed or visibility recovered across clear-window |
| `Expired` | TTL elapsed without fresh observation | `now > expires_at` |
| `Archived` | Historical record retained for audit/evaluation | Post-expiry/resolution retention policy (TBD) |

---

## 6. Network Communication & Draft Event Schema

![AVYUKT Proposed Network Communication Sequence](./images/network-communication.png)

*Editable source:* [`docs/diagrams/network-communication.mmd`](./diagrams/network-communication.mmd)

### Proposed Event Payload Schema (`v0.1-draft` — Not Implemented)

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

> **Placeholder notice:** Coordinates (`0.0, 0.0`), `confidence: 0.0`, timestamps, and `node_id` above are **illustrative schema placeholders**, not live telemetry or test output.

### Key Schema Rules
- **Allowed `event_type` values (draft):** `low_visibility`, `stationary_obstruction`, `node_health_degraded`.
- **No personal identifiers:** Raw video frames, faces, and license plates are **not** included in hazard events.
- **Explicit expiry:** Events without `expires_at` or where `expires_at <= observed_at` MUST be rejected at ingestion.
- **Delayed flag:** Queued events flushed after an outage MUST set `delayed_delivery: true`; if `now > expires_at`, the node drops them locally instead of emitting stale alerts.

---

## 7. Failure Handling & Edge Cases

| Failure Scenario | Proposed Handling | Residual Limitation |
| :--- | :--- | :--- |
| **Stale events** | Mandatory `expires_at` TTL + periodic backend sweep worker; expired events removed from active rider matching | Brief delay possible between real clearance and next expiry sweep |
| **Duplicate alerts** | Deduplication key on `(node_id, event_type, lane_id)` plus client-side per-event cooldown and alert coalescing | Adjacent nodes with overlapping views need spatial clustering (TBD) |
| **Incorrect road direction** | Compare rider bearing against calibrated `road_heading_deg` within configurable tolerance; ignore opposite carriageway | Parallel service roads or tight flyover stacking may still overlap without map-matching |
| **Poor GPS accuracy** | Require rider `accuracy_m` threshold before directional suppression; widen uncertainty or fall back to conservative coarse warning when accuracy degrades | Urban canyons and heavy foliage degrade consumer phone GPS |
| **Network outage (edge)** | Bounded local retry queue on eMMC; exponential backoff; mark late uploads `delayed_delivery: true`; drop if already expired | Riders receive no new warnings from an offline node until connectivity returns |
| **Camera failure / occlusion** | Frame-quality gate detects frozen hashes, black/flat frames, and sudden contrast collapse; emits `node_health_degraded` instead of false "clear road" | Dust, water droplets, or physical tampering can blind an optical camera until cleaned |
| **Extreme fog / darkness** | Visibility classifier flags reduced confidence and low-visibility condition rather than claiming lane is obstruction-free | Pure RGB cameras lose obstruction detection range in dense fog or unlit night glare |
| **Clock skew** | NTP sync (when online); backend validates `observed_at` against receive time and rejects extreme future/past timestamps | Offline cold-boot without RTC backup battery can drift timestamps |
| **Power brownout** | Recommended regulated supply / powered USB hub; MCU watchdog monitors MPU liveness | Extended utility/battery outage disables the roadside node |

---

## 8. Security & Privacy Design Goals (Proposed)

- **Transport security:** TLS 1.2+ for all node-to-backend and backend-to-client links (certificate pinning or mTLS to be evaluated for edge nodes).
- **Per-node identity:** Unique revocable credentials/keys per roadside node; no shared static secrets in source code.
- **Input validation:** Strict schema checks, payload size limits, rate limiting, and replay/timestamp bounds at ingestion.
- **Privacy by minimization:**
  - Edge nodes perform inference locally and transmit structured hazard metadata — **not** continuous raw video.
  - Rider mobile apps (proposed) share coarse, ephemeral location + heading only while active warning mode is opted in; location traces are not retained for user tracking.
- **Public map safety:** Public map endpoints expose aggregated hazard geometry and freshness only — never node credentials, raw device tokens, or rider positions.

---

## 9. Provisional Decisions & Open Questions (ADRs)

| ID | Topic | Status | Open Question / Next Step |
| :--- | :--- | :--- | :--- |
| ADR-01 | Edge compute board | **Selected (reference)** | Arduino UNO Q (`ABX00162`) — validate thermal & CV throughput on physical hardware |
| ADR-02 | Camera interface | **Proposed (TBD)** | Select specific USB UVC camera vs MIPI-CSI + UNO Media Carrier after night/fog testing |
| ADR-03 | Field backhaul | **Open (TBD)** | Onboard Wi-Fi 5 (gateway-dependent) vs external USB 4G/LTE modem |
| ADR-04 | Transport protocol | **Open (TBD)** | HTTPS/REST vs MQTT over TLS |
| ADR-05 | Backend & DB stack | **Open (TBD)** | Choose API framework, geospatial index (e.g., PostGIS / H3 / equivalent), and hosting |
| ADR-06 | CV pipeline & models | **Open (TBD)** | Evaluate classical contrast/visibility estimators + quantized edge object detector |
| ADR-07 | Rider app & map UI | **Open (TBD)** | Choose native/cross-platform mobile or PWA + map tile provider |
| ADR-08 | Time sync offline | **Open (TBD)** | Evaluate RTC battery backup (`VCOIN` / external Qwiic RTC) for offline cold boots |

---

## 10. Related Documentation

- [Root README](../README.md)
- [Hardware Architecture, Pinout & Proposed BOM](./HARDWARE.md)
- Editable diagrams: [`docs/diagrams/`](./diagrams/)
- Rendered assets: [`docs/images/`](./images/)

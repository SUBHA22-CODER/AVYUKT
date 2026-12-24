# AVYUKT — Architecture

> This describes the original **fixed-camera** prototype. The target design, with a motorcycle-mounted camera as the main mode, is in [SYSTEM_ARCHITECTURE.md](./SYSTEM_ARCHITECTURE.md).

> **Status:** Software MVP implemented and tested on synthetic/drawn inputs. Hardware deployment on the **Arduino UNO Q (`ABX00162`)**, live phone camera streaming, BMP280 microcontroller firmware, and HTTPS reverse-proxy deployment are **not yet implemented or tested**.

---

## 1. Implemented Software Architecture

```text
Video source (demo AVI / recorded file / MJPEG or RTSP URL [untested])
  └── edge/avyukt_edge/node.py (Node + Pipeline)
        ├── camera/reader.py        Bounded frame queue, reconnect backoff, URL redaction
        ├── camera/health.py        ONLINE, DEGRADED, DISCONNECTED, FROZEN, UNDER/OVEREXPOSED
        ├── visibility.py           Clear-weather reference comparison (relative class + trend)
        ├── detection.py            YOLOX-nano ONNX on CPU via OpenCV DNN
        ├── obstruction.py          IoU overlap tracker, lane polygon, queue suppression
        ├── sensors.py              Optional BMP280 JSON file consumer (never blocks pipeline)
        ├── events.py               EventLedger (dedup keys, 60s expiry, 15s renew, CLEARED)
        └── publisher.py            Background HTTP sender, bounded backlog, 5s heartbeats
                │
                │  HTTP JSON + Bearer <node key>
                ▼
  └── backend/avyukt_backend/app.py (FastAPI factory)
        ├── schemas.py              Strict Pydantic v2 models (extra="forbid", no NaN/Inf)
        ├── storage.py              What the API needs from a database
        ├── store.py                SQLite file (default)
        ├── postgres.py             PostgreSQL/PostGIS; tables made by migrations/
        ├── matching.py             Straight-line distance, bearing, heading & uncertainty filter
        └── static/                 Served directly (no bundler)
              ├── rider.html/js     Rider web app (/): live GPS or Simulate a ride + speech
              └── console.html/js   Operations console (/console): token-auth node & event view
```

---

## 2. Target Hardware & Full-System Diagrams

The diagrams below were created in the initial design commit (`fb84f7b9`) and are preserved here as the **target architecture reference** alongside editable sources in [`docs/diagrams/`](./diagrams/).

- **System overview:** [`docs/images/system-architecture.png`](./images/system-architecture.png) ([source](./diagrams/system-architecture.mmd))
- **Hardware block diagram:** [`docs/images/hardware-block.png`](./images/hardware-block.png) ([source](./diagrams/hardware-block.mmd))
- **Proposed wiring schematic:** [`docs/images/circuit-wiring.png`](./images/circuit-wiring.png) ([SVG](./diagrams/circuit-wiring.svg))
- **Data flow:** [`docs/images/data-flow.png`](./images/data-flow.png) ([source](./diagrams/data-flow.mmd))
- **Software components (target):** [`docs/images/software-architecture.png`](./images/software-architecture.png) ([source](./diagrams/software-architecture.mmd))
- **Event lifecycle:** [`docs/images/event-lifecycle.png`](./images/event-lifecycle.png) ([source](./diagrams/event-lifecycle.mmd))
- **Network sequence:** [`docs/images/network-communication.png`](./images/network-communication.png) ([source](./diagrams/network-communication.mmd))

![AVYUKT Target System Architecture](./images/system-architecture.png)

> **Key differences between the initial design docs and the implemented MVP:**
> - **Storage:** SQLite by default, or PostgreSQL/PostGIS. Redis is not used.
> - **Transport:** Uses HTTP JSON (`urllib` from edge, `FastAPI` on backend); TLS/HTTPS must be provided by an external reverse proxy.
> - **Event types:** Implemented types are `visibility_degradation` and `stationary_obstruction`; camera/node health travels in heartbeats (`POST /api/v1/nodes/heartbeat`), not as separate events.
> - **Detection:** Runs `YOLOX-nano` ONNX via OpenCV DNN (`cv2.dnn.readNetFromONNX`) on CPU with a lightweight IoU tracker.
> - **Rider app:** Implemented as a static web app served from `/` rather than a native mobile app.
> - **BMP280:** Edge software reads a JSON file (`sensor_file`) instead of speaking I²C directly, because both I²C buses on the Arduino UNO Q belong to the STM32U585 MCU.

---

## 3. Core Design Decisions

1. **When in doubt, say so:** Camera faults, doubtful fog, dark/night frames, and blur report `UNKNOWN` or `DEGRADED`. Rider UI never describes silence as "road is clear".
2. **Fail-safe expiry:** Every event has a 60 s TTL renewed every 15 s while observed. If a node or camera stops (or severe fog hides an obstruction), the event expires rather than being prematurely cleared.
3. **Privacy by minimization:** Rider positions are sent via `POST /api/v1/events/nearby` (never in URLs), excluded from error messages, and never stored. Edge nodes do not store video.
4. **Minimal dependencies:** No bundler, no external ML framework beyond OpenCV, no database server required for local prototyping.

---

## 4. Related Documentation

- [Root README](../README.md)
- [API Reference](./API.md)
- [Hardware & Arduino UNO Q Reference](./HARDWARE.md)
- [Testing & Verification](./TESTING.md)
- [Benchmarks](./BENCHMARKS.md)
- [Safety and Limitations](./SAFETY_AND_LIMITATIONS.md)
- [Plan & Decisions](./PLAN.md)

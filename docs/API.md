# API Reference

JSON over HTTP, UTC timestamps with offset. OpenAPI/Swagger UI is intentionally disabled (`docs_url=None, redoc_url=None, openapi_url=None`).

Error responses use:

```json
{"error": {"code": "...", "message": "..."}}
```

Exact request payloads are defined in [`backend/avyukt_backend/schemas.py`](../backend/avyukt_backend/schemas.py). Unknown fields and `NaN`/`Infinity` values are refused.

## Endpoints

| Method and route | Access | Purpose |
|---|---|---|
| `GET /api/v1/health` | Open | Backend and SQLite database check |
| `POST /api/v1/events` | Bearer node key | Create (`201`), renew, or close (`200`) an event |
| `POST /api/v1/nodes/heartbeat` | Bearer node key | Node and camera status, every 5 s |
| `POST /api/v1/events/nearby` | Open, rate limited | Hazards relevant to a rider (position not stored) |
| `GET /api/v1/nodes` | Bearer admin token | Status of all known nodes |
| `GET /api/v1/events` | Bearer admin token | Latest 100 events with their state history |
| `GET /` | Open | Rider web application |
| `GET /console` | Open (token in UI) | Operations console |

Keys are passed in `Authorization: Bearer <key>`. Each node key can only write for its own `node_id`. All keys and the admin token must be at least 16 characters and distinct.

`POST /api/v1/events/nearby` uses `POST` so rider coordinates stay out of URLs and access logs. Positions are never persisted.

## Limits & Security Headers

- Default rate limits: `120 req/min` per node (and per unauthenticated IP), `600 req/min` per rider IP (in memory, sliding 60 s window).
- Maximum `POST` body size: `16,384` bytes; `Content-Length` header required (`411` if missing).
- Response headers: `X-Content-Type-Options: nosniff`, `Referrer-Policy: no-referrer`, `Cache-Control: no-store`, `Content-Security-Policy: default-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'`.

## Event Lifecycle

`CANDIDATE -> CONFIRMED -> CLEARED | RETRACTED | EXPIRED`

- A node sends the same `event_id` again to renew or update an event. Copies with the same or an older `observed_at` return `200` (`"result": "duplicate"`) and change nothing.
- Events default to 60 s lifetime and are renewed every 15 s while the hazard persists. If a node or camera fails, events expire automatically.
- `CLEARED` and `RETRACTED` are final. An `EXPIRED` event can be renewed by a fresh observation (e.g., after a network outage). The current edge node never emits `RETRACTED`.
- Camera and node health travel in `POST /api/v1/nodes/heartbeat`, not as hazard events.

## Status / Error Codes

| HTTP / Code | Meaning |
|---|---|
| `401 UNAUTHORIZED` | Missing or unknown node key / admin token |
| `403 WRONG_NODE` | Node key belongs to a different `node_id` |
| `409 EVENT_CLOSED`, `EVENT_ID_IN_USE` | Event already closed, or ID belongs to another node/event type |
| `410 EVENT_EXPIRED`, `EVENT_TOO_OLD` | Event already expired, or `observed_at` is over 120 s old |
| `411 LENGTH_REQUIRED` | Missing or non-numeric `Content-Length` on `POST` |
| `413 PAYLOAD_TOO_LARGE` | Request body exceeds 16 KB |
| `422 INVALID_PAYLOAD`, `FUTURE_TIMESTAMP`, `TTL_TOO_LONG` | Schema mismatch, clock skew > 10 s ahead, or TTL > 600 s |
| `429 RATE_LIMITED` | Sliding-window rate limit exceeded |
| `503 DATABASE_UNAVAILABLE` | SQLite error (nothing stored) |

## Example Payloads

### `POST /api/v1/events/nearby`

```json
{
  "latitude": 22.5780,
  "longitude": 88.3639,
  "accuracy_m": 8,
  "heading_deg": 180,
  "speed_mps": 14
}
```

### `POST /api/v1/events`, format 2.0

```json
{
  "schema_version": "2.0",
  "event_id": "0b8f3c1e-6a0e-4a55-9a52-6a1f2f2b7c01",
  "node_id": "NODE-01",
  "camera_id": "camera-1",
  "event_type": "stationary_obstruction",
  "source_type": "roadside_camera",
  "severity": "HIGH",
  "latitude": 22.5726,
  "longitude": 88.3639,
  "location_quality": "NODE_POSITION",
  "location_accuracy_m": null,
  "road_direction_deg": 180.0,
  "affects_all_directions": false,
  "confidence": 0.69,
  "validation_state": "CONFIRMED",
  "object_label": "car",
  "lane_occupied": true,
  "detector_version": "yolox_nano",
  "evidence": {},
  "simulated": false,
  "observed_at": "2026-12-24T00:00:00+00:00",
  "created_at": "2026-12-24T00:00:00+00:00",
  "expires_at": "2026-12-24T00:01:00+00:00"
}
```

- `event_type` may also be `camera_health` or `node_health`. These need `health_state` and are never shown to riders.
- `location_quality` is `ESTIMATED`, `NODE_POSITION` or `UNKNOWN`. With `UNKNOWN`, both coordinates must be `null`, and the event never reaches a rider. Coordinates are never guessed.
- `evidence` holds up to 20 small measured values. It never holds images.
- `severity` is `LOW` for candidates, `HIGH` for severe visibility or a confirmed obstruction in the lane, and `MEDIUM` otherwise.
- **Mobile heartbeats** (`"mode": "mobile"`) must not contain a position. The server refuses one that does.

### Older format 1.0

Still accepted. It has no `severity`, `location_quality`, `camera_id`, `evidence` or `simulated`; the server fills these in.

```json
{
  "schema_version": "1.0",
  "event_id": "NODE-01-obs-1",
  "node_id": "NODE-01",
  "event_type": "stationary_obstruction",
  "source_type": "roadside_camera",
  "latitude": 22.5726,
  "longitude": 88.3639,
  "road_direction_deg": 180.0,
  "affects_all_directions": false,
  "confidence": 0.69,
  "validation_state": "CONFIRMED",
  "visibility_class": null,
  "object_label": "car",
  "lane_occupied": true,
  "detector_version": "yolox_nano",
  "observed_at": "2026-12-23T00:00:00+00:00",
  "created_at": "2026-12-23T00:00:00+00:00",
  "expires_at": "2026-12-23T00:01:00+00:00"
}
```

## Rider Matching Rules

Implemented in [`backend/avyukt_backend/matching.py`](../backend/avyukt_backend/matching.py) (demonstrator defaults, not tuned optima):

- **Dropped:** > 1000 m away (minus GPS slack up to 200 m), behind the rider (`off_course > 90°`), or affecting traffic travelling > 90° off the rider's heading (unless `affects_all_directions` is `true`, e.g., visibility degradation — which must still be ahead).
- **`UNCERTAIN`:** `accuracy_m > 50`, missing heading/speed or `speed_mps < 2.5`, within GPS error, `off_course` between 60° and 90°, unknown `road_direction_deg`, or direction difference between 45° and 90°. Uncertain matches alert only within `500 m`.
- **Alert gate:** Only `CONFIRMED` events with `confidence >= 0.4` trigger `alert: true`. `CANDIDATE` events are returned silently.
- **`coverage`:** `ACTIVE` (online camera nearby), `DEGRADED` (node heartbeat seen within 20 s, camera not `ONLINE`), or `NONE`.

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
| `GET /api/v1/health` | Open | Backend and database check |
| `GET /api/v1/health/live` | Open | The program is running; the database is not checked |
| `GET /api/v1/health/ready` | Open | The database answers and its tables fit this version |
| `POST /api/v1/events` | Bearer node key | Create (`201`), renew, or close (`200`) an event |
| `POST /api/v1/nodes/heartbeat` | Bearer node key | Node and camera status, every 5 s |
| `POST /api/v1/events/nearby` | Open, rate limited | Hazards relevant to a rider (position not stored) |
| `GET /api/v1/nodes` | Bearer admin token | Status of all nodes that ever reported, and the names of those that never did |
| `GET /api/v1/events` | Bearer admin token | Latest 100 events with their state history. `?status=active` or `closed` for one kind only |
| `GET /api/v1/events/{event_id}` | Bearer admin token | One event with its history |
| `PATCH /api/v1/events/{event_id}/status` | Bearer admin token | Close an event: `{"state": "CLEARED"}` or `"RETRACTED"` |
| `GET /api/v1/replay`, `GET /api/v1/replay/video` | Bearer admin token | Recorded video only: latest results with a picture, and the video itself. `404` if none is replayed |
| `POST /api/v1/replay/video?camera=&kind=&road_top=`, `GET /api/v1/replay/upload` | Bearer admin token | Play an uploaded video instead (raw body, up to 500 MB), and how far that is. `404` unless `scripts/run_dashboard.py` runs |
| `GET /api/v1/replay/demos`, `POST /api/v1/replay/demos/{name}` | Bearer admin token | The ready demonstrations on this computer, and starting one |
| `GET /api/v1/live` | Bearer admin token | Latest picture and results of a live camera started with `--live-view`. `404` if none is connected |
| `POST`, `GET`, `DELETE /api/v1/live/camera` | Bearer admin token, only from the same computer | Connect a phone (`address`, `user`, `password`, `camera`: `fixed` or `motorcycle`, `road_top`), ask whether it is connected, disconnect. `409` says what is wrong with the phone. The login is not stored |
| `GET /api/v1/environment` | Bearer admin token | Latest light, temperature and pressure of the sensor board, each with a status. Old values are left out. `404` without a board |
| `POST /api/v1/nodes/register` | Bearer admin token | `{"node_id": "BIKE-1"}` returns a key, shown once (`201`) |
| `DELETE /api/v1/nodes/{node_id}/key` | Bearer admin token | Revoke a registered key. The answer says how many of the node's hazards still warn riders (`hazards_live`). Add `?hazards=retract` to withdraw them in the same step, if the node is not to be trusted. Without it they stay until they expire, at most ten minutes |
| `GET /` | Open | Rider web application |
| `GET /console` | Open (token in UI) | Operations console |

Keys are passed in `Authorization: Bearer <key>`. Each node key can only write for its own `node_id`. All keys and the admin token must be at least 16 characters and distinct.

`POST /api/v1/events/nearby` uses `POST` so rider coordinates stay out of URLs and access logs. Positions are never persisted.

## Limits & Security Headers

- Default rate limits: `120 req/min` per node (and per unauthenticated IP), `600 req/min` per rider IP (in memory, sliding 60 s window).
- Maximum `POST` and `PATCH` body size: `16,384` bytes; `Content-Length` header required, and no chunked bodies (`411`).
- Text values must not contain the NUL character.
- Response headers: `X-Content-Type-Options: nosniff`, `Referrer-Policy: no-referrer`, `Cache-Control: no-store`, `Content-Security-Policy: default-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'`.

## Event Lifecycle

`CANDIDATE -> CONFIRMED -> CLEARED | RETRACTED | EXPIRED`

- A node sends the same `event_id` again to renew or update an event. Copies with the same or an older `observed_at` return `200` (`"result": "duplicate"`) and change nothing.
- Events default to 60 s lifetime and are renewed every 15 s while the hazard persists. If a node or camera fails, events expire automatically.
- `CLEARED` and `RETRACTED` are final. An `EXPIRED` event can be renewed by a fresh observation (e.g., after a network outage). The current edge node never emits `RETRACTED`.
- **Late events (format 2.0):** accepted for up to 7 days after the observation. If the event has not expired it warns riders; if it has, the answer is `201` with `"result": "stored_expired"` and it is only kept as history. Format 1.0 keeps its 120 s limit.
- Each history entry has a `source`: `NODE`, `OPERATOR` or `SYSTEM` (time ran out).
- After 24 hours, `node_id` and `camera_id` of `mobile_camera` events become `null`.
- The current state of camera and node travels in heartbeats. Faults are also recorded as `camera_health` and `node_health` events: one event per fault, renewed every 5 minutes while it lasts and `CLEARED` when it ends. Riders never see them.

## Status / Error Codes

| HTTP / Code | Meaning |
|---|---|
| `401 UNAUTHORIZED` | Missing or unknown node key / admin token |
| `403 WRONG_NODE` | Node key belongs to a different `node_id` |
| `409 EVENT_CLOSED`, `EVENT_ID_IN_USE` | Event already closed, or ID belongs to another node/event type |
| `404 EVENT_NOT_FOUND`, `NODE_NOT_FOUND` | Unknown event, or node without a registered key |
| `409 NODE_EXISTS` | The node already has a key; revoke it first |
| `410 EVENT_EXPIRED` | Format 1.0 only: already expired |
| `410 EVENT_TOO_OLD` | Observed over 7 days ago (format 2.0) or 120 s ago (1.0) |
| `422 FUTURE_TIMESTAMP` | Node clock more than 10 s ahead. The node keeps the event and sends it again later |
| `411 LENGTH_REQUIRED` | Missing or non-numeric `Content-Length`, or a chunked body, on `POST` or `PATCH` |
| `413 PAYLOAD_TOO_LARGE` | Request body exceeds 16 KB |
| `422 INVALID_PAYLOAD`, `TTL_TOO_LONG` | Schema mismatch, or TTL > 600 s |
| `429 RATE_LIMITED` | Sliding-window rate limit exceeded |
| `500 INTERNAL_ERROR` | Fault in the server; details are in its log only |
| `503 DATABASE_UNAVAILABLE` | Database error (nothing stored); send again later |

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

Each hazard in the answer has the fields of the event that a rider needs, and:

| Field | Meaning |
|---|---|
| `distance_m`, `bearing_deg` | From the rider to the hazard. Rounded to 10 m and 1 degree; 0 is north |
| `location_accuracy_m` | How far the hazard's position may be off, or `null` |
| `road_direction_deg`, `affects_all_directions` | Whose traffic it concerns |
| `match`, `match_reasons` | `MATCH`, or `UNCERTAIN` with the reasons |
| `alert`, `age_s`, `expires_in_s` | Whether to warn, and how old and how long valid |

No position is sent back. The distance and bearing do let the rider's own device work out roughly where the hazard is; that is their purpose. The node is never named.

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
- `location_state` in a mobile heartbeat says how well the node knows its position: `OK`, `NO_SPEED`, `MISSING`, `STALE`, `INVALID`, `JUMPED`, `NOT_CONFIGURED` or `UNKNOWN` (camera not working).
- `input` is `live` or `recorded`, and `machine` names the computer that did the work, read from the hardware. The dashboard groups nodes into LIVE, RECORDED REPLAY and SIMULATION; a node that does not say is never shown as live.
- `analysed_fps`, `skipped_frames`, `result_delay_ms` and `objects` in a heartbeat say how fast the node really works and what the latest picture shows. `result_delay_ms` starts when a picture arrives at the node; the phone's delay is not included. `chip_temperature_c` is the processor's own sensor and is left out where there is none. **Update the backend before the nodes:** an older backend refuses these fields.
- `light_sensor` in a heartbeat is optional: `sensor_id`, `illuminance_lx`, `timestamp`, `status` and `simulated`. The node leaves it out when no light sensor was ever found.
- `GET /api/v1/nodes` adds `registered` (`false` once the key is revoked) and, beside the list, `never_reported`: names of nodes with a key but no heartbeat yet. It never contains keys.
- `GET /api/v1/nodes` adds `clock_offset_s`: how far the node's clock was ahead of the server at its last heartbeat, network delay included. Negative means behind.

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

- **Dropped:** > 1000 m away (minus the accuracy of the rider's and the hazard's position, together up to 200 m), behind the rider (`off_course > 90°`), or affecting traffic travelling > 90° off the rider's heading (unless `affects_all_directions` is `true`, e.g., visibility degradation — which must still be ahead).
- **`UNCERTAIN`:** `accuracy_m > 50`, missing heading/speed or `speed_mps < 2.5`, within GPS error, `off_course` between 60° and 90°, unknown `road_direction_deg`, or direction difference between 45° and 90°. Uncertain matches alert only within `500 m`.
- **Alert gate:** Only `CONFIRMED` events with `confidence >= 0.4` trigger `alert: true`. `CANDIDATE` events are returned silently.
- **Several reports of one hazard:** reports by different nodes are merged when they have the same type and direction and are within 30 m (obstruction) or 300 m (visibility). `reports` counts them. The earliest gives the id and position; state and confidence come from the single best report, so several weak reports never add up to an alert.
- **`coverage`:** `ACTIVE` (online camera nearby), `DEGRADED` (node heartbeat seen within 20 s, camera not `ONLINE`), or `NONE`.

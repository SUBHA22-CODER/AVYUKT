# AVYUKT System Architecture

- **Date:** 2026-12-24
- **Status:** Proposed target architecture, awaiting approval
- **Main deployment:** motorcycle-mounted smartphone camera
- **Optional deployment:** fixed roadside camera, which is what the current code supports

This document describes where AVYUKT is going. [ARCHITECTURE.md](./ARCHITECTURE.md) describes the prototype as built. See also the [audit](./AUDIT_REPORT.md), [plan](./IMPLEMENTATION_PLAN.md) and [decisions](./TECHNICAL_DECISIONS.md).

**Labels used throughout**

| Label | Meaning |
|---|---|
| **[Existing]** | In the repository and tested, at least with synthetic input |
| **[Planned]** | Design chosen, not built |
| **[Experimental]** | Needs research, and may not work well enough |
| **[Unverified]** | An assumption that has not been checked |

## 1. System overview

AVYUKT warns riders about hazards that another rider's camera has already passed.

This matters because a bike's own camera gives its rider little time. At 80 km/h, with a 2-second reaction and braking at 5 m/s² (illustrative values), stopping takes about 94 m. A small model on a phone image may only recognise objects much closer than that. **The main benefit is therefore to riders coming behind**, not to the rider carrying the camera.

```mermaid
flowchart TB
    subgraph BIKE["Motorcycle A: observes"]
        PHONE["Smartphone<br/>camera, GPS, heading"]
        EDGE["Arduino UNO Q<br/>vision and event creation"]
        QUEUE[("Event queue on disk")]
        MCU["STM32 microcontroller<br/>BMP280, BH1750"]
        PHONE -->|video and location| EDGE
        MCU -->|temperature, pressure, light| EDGE
        EDGE --> QUEUE
    end
    subgraph SERVER["Backend"]
        API["FastAPI"]
        DB[("PostgreSQL + PostGIS")]
        API <--> DB
    end
    subgraph OTHERS["Users"]
        RIDER["Motorcycle B: rider app"]
        CONSOLE["Operations console"]
    end
    QUEUE -->|events, retried until handled| API
    RIDER -->|position by POST, not stored| API
    API -->|relevant hazards| RIDER
    API -->|health and events| CONSOLE
```

## 2. Components

| Component | Today | Target |
|---|---|---|
| Video input | [Existing] files and MJPEG; RTSP [Unverified] | Phone stream while riding [Unverified] |
| Camera health | [Existing] | Add blur and resolution change [Planned] |
| Visibility | [Existing] fixed camera only | Method without a fixed reference [Experimental] |
| Object detection | [Existing] YOLOX-nano on OpenCV | Swappable runtime [Planned]; debris classes [Experimental] |
| Tracking | [Existing] overlap tracker | Compare with ByteTrack [Experimental] |
| Stationary check | [Existing] fixed camera only | Compensate for the bike's motion [Experimental] |
| Location and heading | Fixed values in settings | From the phone [Unverified] |
| Event queue | [Existing] on disk | Keep |
| Backend API | [Existing], with registration and status changes | Keep |
| Database | [Existing] SQLite or PostgreSQL/PostGIS | PostgreSQL/PostGIS |
| Rider app | [Existing] one hazard shown at a time | Map, list, offline state [Planned] |
| Operations console | [Existing] | Extend for mobile nodes [Planned] |
| BMP280, BH1750 | [Existing] file reader, mock source, microcontroller program [Unverified] on hardware | Verify with the sensors |

## 3. Data flow

```mermaid
flowchart LR
    F["Frame"] --> H{"Camera<br/>healthy?"}
    H -->|no| HE["Health event"]
    H -->|yes| V["Visibility"]
    H -->|yes| D["Detection"] --> T["Tracking"]
    L["Location, speed,<br/>heading"] --> M["Motion<br/>compensation"]
    T --> M --> S{"Stationary and<br/>in the bike's path?"}
    S -->|cannot tell| N["No hazard event"]
    S -->|yes, over several frames| E["Hazard event"]
    V -->|persistent| E
    E --> Q[("Queue on disk")]
    HE --> Q
    Q --> B["Backend"]
```

Every stage may answer "unknown". Unknown never becomes "clear", and is never shown to riders as safe.

## 4. Motorcycle deployment

| Part | Responsibility | Status |
|---|---|---|
| Smartphone | Camera, GPS, heading, internet through its hotspot | [Unverified] |
| UNO Q Linux processor | Vision, events, disk queue, sending | [Unverified] at sustained load |
| UNO Q microcontroller | BMP280 and simple hardware control | [Planned] |
| Bike power | Stable 5 V supply rated for at least 3 A | [Unverified] |
| Mounting | Fixed angle, vibration and weather protection | Not designed |

### Open question: one phone or two?

The phone would have to stream video, share its location and give warnings. A browser page needs to stay on screen to do its part, and so might a camera app. These options must be checked before Phase 6:

1. **One web page does everything** (camera, GPS, warnings). Simplest for the rider. Needs HTTPS, and its performance is unknown.
2. **A camera app in the background plus the rider page.** Depends on the app and phone.
3. **A native Android app.** Most control, most work.
4. **A second phone** for warnings. Easiest for early tests.

**Recommendation:** use option 4 for early tests, and evaluate option 1 for the product. In the cooperative model, the observing bike and the warned bike are normally different anyway.

## 5. Computer vision on a moving camera

### 5.1 Visibility without a fixed reference [Experimental]

The current method compares each image with a clear-weather picture of the same view. On a moving bike no such picture exists.

| Approach | How it helps | Main weakness |
|---|---|---|
| **Image statistics:** contrast, edge density, sharpness, over several seconds | Cheap, explainable, runs on a CPU | Empty roads, shade and dusk can look like fog |
| **Haze measures,** such as the dark channel prior | Designed to work from a single image | Fails on bright sky, white vehicles and at night |
| **Road and horizon model:** how contrast fades with distance up the road | Published for vehicle-mounted cameras; close to the real effect of fog | Needs a visible road and horizon; daytime; bike lean |
| **Rolling baseline:** compare with the last few minutes of the same ride | Adapts to the camera and light | Cannot tell if the ride *starts* in fog |
| **Small learned classifier** | Can combine many cues | Needs labelled local data |

**Recommendation:** build the image-statistics method first, restricted to the road region and smoothed over time. Add the rolling baseline as supporting evidence. Then compare it with a learned classifier on the same labelled clips.

Rules:

- Output stays `CLEAR`, `REDUCED`, `SEVERE` or `UNKNOWN`. `UNKNOWN` is kept because the three classes alone would force a guess at night or with a dirty lens.
- Motion blur, darkness, glare, rain on the lens and defocus are checked before fog is considered.
- No distance in metres is claimed without a validated calibration.
- The BMP280 is never an input.

### 5.2 Stationary objects from a moving bike [Experimental]

On a moving bike, a parked car grows and slides out of view, while a car travelling at the same speed stays still in the image. "Not moving in the image" is therefore the wrong test.

| Approach | Idea | Cost and weakness |
|---|---|---|
| **Closing-speed check** | Estimate distance from where the object touches the road. If distance shrinks at the bike's own speed, the object is stationary. | Very cheap. Needs speed, camera height and horizon. Sensitive to pitching and leaning. |
| **Sparse optical flow with a road-plane model** | Estimate how the road moves in the image, then find objects that do not fit | Moderate. Weak on plain roads, in rain and with motion blur. |
| **Visual odometry** | Reconstruct the camera's full movement | Expensive. One camera cannot give true scale without speed. |
| **Phone motion sensors** | Correct for lean and pitch | Depends on access and time alignment. |

**Recommendation:** evaluate the closing-speed check first, with sparse optical flow to correct for camera shake. Treat full visual odometry as optional research.

Why distance matters: with a 65° view, a 416-pixel-wide image and a camera 1.2 m high, an object 50 m away touches the road only about 8 pixels below the horizon. A 1-pixel error changes the distance by roughly 13%. At 20 m it is about 20 pixels and 5%. Reliable judgement is more likely at short range.

Working rules for the first version:

- Decide only when speed is known and the bike is moving fast enough. Otherwise return `UNKNOWN`.
- Require several consistent frames. At 80 km/h an object first recognised at 50 m is in view for about 2 seconds, giving about 4 frames at 2 per second, or 11 at 5 per second.
- Replace the fixed lane polygon with an estimate of the bike's path.
- The fixed-camera logic stays separate, and must never run on a moving node.
- When the bike itself is stopped, do not report surrounding traffic.

**Go/no-go:** if Phase 2 cannot meet its agreed targets, the motorcycle node still reports visibility and unconfirmed vehicle sightings, and stationary detection stays marked experimental.

### 5.3 Debris and obstructions [Experimental]

The current model cannot name rocks, trees or fallen cargo. The path to supporting them:

1. **Review datasets.** Candidates include the India Driving Dataset, RDD2022 (mainly road-surface damage), Lost and Found (small objects on roads) and ACDC (fog, night, rain, snow). Their contents, licences and fit have **not** been reviewed yet.
2. **Assess quality:** Indian roads, bike-height view, object distance, label accuracy.
3. **Train or fine-tune** on a computer with suitable resources. This laptop has no dedicated GPU, so that needs a separate decision.
4. **Evaluate** on clips never used for training, reporting misses and false alarms by class and distance.
5. **Only then** list a class as supported.

An alternative to evaluate is detecting "something on the road surface" without naming it. That may suit debris better than a fixed list of classes.

## 6. Edge processing

- One process, as today, with clear interfaces: `FrameSource`, `Detector`, and new `LocationSource` and `MotionEstimator` interfaces.
- **Two node modes:** `mobile` and `roadside`. The mode selects the visibility and stationary logic.
- **Detector runtime is swappable.** OpenCV and ONNX Runtime both sit behind the existing `Detector` interface.
- **Newest frame wins.** If processing falls behind, old frames are dropped and counted.
- **Sampling rate becomes a setting.** Short model-only tests suggest 2 frames per second may be realistic on the UNO Q and 5 may not. Neither has been shown under sustained load.

## 7. Event design

New fields need a new schema version. The backend accepts versions 1.0 and 2.0 side by side during the change.

| Field | Purpose |
|---|---|
| `event_id` | UUID |
| `event_type` | Existing two types, plus `camera_health` and `node_health` |
| `source_type` | `roadside_camera` or `mobile_camera` |
| `severity` | `LOW`, `MEDIUM`, `HIGH` |
| `latitude`, `longitude` | Best estimate of the **hazard's** position, or null |
| `location_quality` | See below |
| `location_accuracy_m` | Estimated error, or null |
| `road_direction_deg` | Travel direction of affected traffic |
| `confidence` | Heuristic score, not a probability |
| `observed_at`, `expires_at` | When it was seen and when it stops being trusted |
| `evidence` | Small set of measured values. No images. |

| `location_quality` | Meaning | Can alert riders? |
|---|---|---|
| `ESTIMATED` | Bike position plus estimated distance | Yes |
| `NODE_POSITION` | Position of the camera, not the hazard | Yes, with a wider margin |
| `UNKNOWN` | No usable GPS | No. Stored and shown to operators only. |

A location is never invented. Without GPS both coordinates are null.

### Severity (starting proposal, to be agreed in Phase 1)

| Severity | Example |
|---|---|
| `HIGH` | Severe visibility, or a confirmed obstruction in the travel path |
| `MEDIUM` | Reduced visibility, or an obstruction with an uncertain lane |
| `LOW` | Unconfirmed sightings |

Severity describes how serious the hazard is. Confidence describes how sure the system is. They stay separate.

### Lifecycle

```mermaid
stateDiagram-v2
    [*] --> CANDIDATE: weak evidence
    [*] --> CONFIRMED: strong evidence
    CANDIDATE --> CONFIRMED: more frames or another node agrees
    CANDIDATE --> EXPIRED: time runs out
    CONFIRMED --> EXPIRED: time runs out
    EXPIRED --> CONFIRMED: seen again
    CANDIDATE --> RETRACTED: found to be wrong
    CONFIRMED --> RETRACTED: found to be wrong
    CONFIRMED --> CLEARED: seen to be gone
    CLEARED --> [*]
    RETRACTED --> [*]
```

These are the five states the backend already uses. What changes for a moving node:

- **A bike cannot renew its events,** because it has ridden past. Mobile events need a longer life, with confidence falling as they age. Starting values to evaluate: 10 minutes for obstructions and 5 for visibility. The backend's current maximum is 10 minutes.
- **Riding past is not proof the hazard is gone.** Only expiry, an operator or a later clear observation can end the event.
- **Agreement between bikes** [Existing]: live reports of the same type, close in place and direction, are shown to riders as one and counted. They do not raise confidence, because how much they should has not been measured.

## 8. Backend

FastAPI stays, along with its authentication, validation and limits. Endpoints:

| Endpoint | Status |
|---|---|
| `GET /api/v1/health` | [Existing], also `/health/live` and `/health/ready` |
| `POST /api/v1/events`, `GET /api/v1/events` | [Existing] |
| `POST /api/v1/events/nearby` | [Existing]; stays `POST` |
| `GET /api/v1/events/{event_id}` | [Existing], operators only |
| `PATCH /api/v1/events/{event_id}/status` | [Existing], operators only |
| `POST /api/v1/nodes/heartbeat`, `GET /api/v1/nodes` | [Existing] |
| `POST /api/v1/nodes/register`, `DELETE /api/v1/nodes/{node_id}/key` | [Existing], operators only |

**Late events:** [Existing] events in format 2.0 are accepted for 7 days. They alert riders only if they have not expired; otherwise they are history.

### Rider matching

The existing rules stay and are extended:

| Factor | Today | Planned change |
|---|---|---|
| Distance | Within 1 km, allowing for the accuracy of both positions | Keep |
| Approaching | Hazard must be ahead of the rider | Keep |
| Direction | Compared with the affected traffic | Keep |
| Confidence | At least 0.4 to alert | Reduce with age; needs field data first |
| Event age | Expiry only | Older events alert more cautiously |
| Severity | Not used | Order of alerts, and whether to repeat |
| Road | Straight line only | Road-map matching is optional future work |

An uncertain match alerts only at close range, as today.

## 9. Database

```mermaid
erDiagram
    nodes |o..o{ hazard_events : reports
    node_keys |o..o| nodes : "lets in"
    hazard_events ||--o{ event_history : has
    nodes {
        text node_id PK
        geography fixed_position "roadside only"
        timestamptz last_seen
        jsonb heartbeat "latest only"
    }
    node_keys {
        text node_id PK
        text key_hash UK "SHA-256"
        timestamptz created_at
    }
    hazard_events {
        text event_id PK
        text node_id "removed after 24 h for mobile"
        text event_type
        text severity
        text state
        geography position "may be null"
        text location_quality
        double location_accuracy_m
        double confidence
        jsonb evidence
        timestamptz observed_at
        timestamptz expires_at
    }
    event_history {
        bigint id PK
        text event_id FK
        text state
        text source "NODE, OPERATOR or SYSTEM"
        timestamptz at
    }
```

- PostGIS `geography` columns with a spatial index provide distance search in metres.
- The full definition, with all checks and indexes, is `backend/avyukt_backend/migrations/versions/0001_initial.py`.
- The spatial index covers only live hazards, so history does not slow the search down.
- The database itself refuses a position on a mobile heartbeat.

Differences from the first design, all to keep it simpler:

| First design | Built | Reason |
|---|---|---|
| `event_id` as UUID | Text | Old 1.0 ids are not UUIDs, and changing them would let a repeated event be stored twice |
| Table `event_evidence` | A column | There is exactly one small record per event |
| Table `node_heartbeats` | Latest one only | Nothing uses the history yet; it would grow by 17,000 rows per node per day |
| `node_id` as foreign key | Plain text | An event may arrive before the node's first heartbeat |

- Images and video are never stored in the database.
- SQLite stays the default. Both databases pass the same tests; removing SQLite is a decision for the owner.

## 10. Rider application

The existing app is kept and extended with plain JavaScript modules. No framework is introduced.

| Feature | Status |
|---|---|
| GPS, speech, vibration, keeping the screen on, simulated ride | [Existing] in code; [Unverified] on a phone |
| "No hazards reported" never means clear | [Existing], tested |
| Hazard list and map | [Existing], tested in a browser. The map is a schematic of distance and direction, not a road map |
| Loading, empty, error, offline and reconnecting states | [Existing], tested in a browser |
| Accessible layout from 360 px to desktop | [Existing]; automatic checks only, no phone |

- **While riding:** voice first, one clear message, no touch needed. The map and list are for use when stopped.
- **Map tiles:** the current page policy blocks outside servers, and outside tiles would reveal the rider's area. For now the app draws distance rings and hazards itself and says that it shows no roads. Self-hosted tiles for a limited region remain possible.
- **Updates:** checking every 2 seconds works today and stays. Measured in Phase 6 on one laptop: 0.3 to 2.2 s from report to announcement. WebSockets are not needed for that; a mobile network has not been measured.
- **Offline:** say clearly that hazard information is unavailable. Old hazards are never shown as current.

## 11. Network and failure handling

```mermaid
sequenceDiagram
    participant E as Edge node
    participant Q as Disk queue
    participant B as Backend
    participant R as Rider app
    E->>Q: save event first
    Q->>B: POST event
    B--xQ: no network
    Note over Q: wait, retry with longer gaps
    Q->>B: POST same event again
    B-->>Q: stored, or already known
    Q->>Q: mark as delivered
    R->>B: POST position
    B-->>R: relevant, unexpired hazards
```

| Failure | Behaviour | Status |
|---|---|---|
| Network lost | Keep detecting; queue on disk; retry at most 10 s apart | [Existing] |
| Something else answers, such as a Wi-Fi login page | Not counted as delivered; redirects are not followed, so the node's key stays private | [Existing] |
| Answer lost after the event was stored | Sent again; the backend recognises it | [Existing] |
| Event refused as invalid | Dropped with the reason in the log; the next one is sent | [Existing] |
| Node clock wrong | Shown to operators. Slightly ahead: events wait. Far wrong: events expire or are refused | [Existing] |
| Node restarts | Continue sending saved events | [Existing] |
| Queue full | Drop expired events first, then the oldest, with a log entry and count | [Existing] |
| Same event sent twice | Stored once | [Existing] |
| Camera lost, frozen or covered | Stop reporting hazards, report the fault, never say "clear" | [Existing] |
| GPS missing, old, impossible or jumping | No stopped vehicles are claimed; fog is sent with location `UNKNOWN` and again once the position is back; operators see the fault | [Existing] |
| Database down, restarting or frozen | Refuse with an error so the node retries | [Existing] |
| Backend down | Rider app says information is unavailable | [Existing] |
| Board loses power | Queue survives; unsaved work is lost | Process kill [Existing]; real power cut [Unverified] |

**On the road,** a laptop backend is normally unreachable from another network. Bench tests can use the laptop on the shared hotspot. A road trial needs a reachable server with HTTPS, which is a separate decision.

## 12. Privacy

- Rider positions for matching: sent by `POST`, never stored, never logged. [Existing]
- Mobile heartbeats carry **no position**. [Existing]
- Events hold the hazard's position, not the rider's route. The database link to the node is removed after 24 hours. [Existing] Server logs also name the node and event id, so they must not be kept longer than that.
- No video leaves the bike and none is kept. [Existing] for the edge program
- Road recordings for datasets need separate consent, blurring and retention rules before any recording.

## 13. Hardware responsibilities

- **Linux processor:** all vision, networking and storage.
- **Microcontroller:** BMP280 and BH1750 through the official Bridge. It controls the I²C pins, so Linux cannot read the sensor directly.
- `/dev/ttyHS1` belongs to Arduino's router service and is **never opened** by AVYUKT.
- Existing microcontroller firmware and its backup are preserved.
- BMP280 readings are context only. The sensor measures temperature and pressure, not fog or humidity.
- Pin connections are taken from official Arduino documentation at the time of wiring, not from this document.

## 14. Technology choices

| Technology | Why, and what it solves | Integration cost | MVP? |
|---|---|---|---|
| Python, OpenCV | Already runs the edge program | None | Required |
| FastAPI, Pydantic | Already runs and validates the API | None | Required |
| YOLOX-nano | Existing detector, small, Apache 2.0 | None | Required as the baseline |
| ONNX Runtime | OpenCV on the current board image cannot run the model | Low: one new package behind an existing interface | Required for the UNO Q, optional on a laptop |
| ByteTrack | May keep object identity better when detections are weak | Medium: new code, more tuning | Optional, only if it beats the current tracker |
| Sparse optical flow | Corrects for camera movement; included in OpenCV | Medium: research and tuning | Required for mobile stationary detection, if it proves effective |
| SQLite on the node | Keeps unsent events across restarts; included in Python | Low | Required |
| PostgreSQL + PostGIS | Spatial search, several users at once | High: server, migration, tests | Required by project decision; SQLite is enough for a single-machine demo |
| SQLAlchemy, Alembic | Database access and controlled schema changes | Medium | Required with PostgreSQL |
| Docker Compose | Starts the backend and database the same way everywhere | Medium | Required for the PostgreSQL phase |
| GitHub Actions | Runs tests on every change | Low | Required |
| Ruff | Linting and formatting in one tool | Low | Required |
| mypy | Finds type mistakes | Low to medium | Optional |
| Structured logs | Makes failures searchable; possible with Python's own logging | Low | Required |
| Leaflet | Interactive map without a framework | Low for code, medium for self-hosted tiles | Required for the map |
| WebSockets | Faster updates than checking every 2 s | Medium: connections, reconnects | Optional |
| React, TypeScript, Next.js, Tailwind | No current need | High: rebuild of working code | Not used |

## References

- N. Hautière et al., "Automatic fog detection and estimation of visibility distance through use of an onboard camera", *Machine Vision and Applications*, 2006.
- K. He, J. Sun, X. Tang, "Single Image Haze Removal Using Dark Channel Prior", CVPR 2009.
- Y. Zhang et al., "ByteTrack: Multi-Object Tracking by Associating Every Detection Box", ECCV 2022.
- [Arduino UNO Q power specification](https://docs.arduino.cc/tutorials/uno-q/power-specification/) and [user manual](https://docs.arduino.cc/tutorials/uno-q/user-manual/)

The three papers are cited from general knowledge as starting points. They were not reviewed in detail during Phase 0.

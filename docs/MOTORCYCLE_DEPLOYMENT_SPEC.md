# Motorcycle deployment

> **Nothing in this document has been tried on a motorcycle.** Installation values are in [`config/motorcycle_profile.yaml`](../config/motorcycle_profile.yaml), all still `NOT_MEASURED`. `python scripts/profile_report.py` lists what is known.

## Who does what

```mermaid
flowchart LR
    P["Phone on the motorcycle<br/>camera, GPS, speed, heading"] -->|"video and position, own hotspot"| Q["UNO Q, Linux<br/>vision, tracking, events, offline queue"]
    M["UNO Q, microcontroller<br/>BMP280, BH1750"] -->|Bridge| Q
    Q -->|"events, mobile network"| B["Backend and database"]
    B --> R["Rider warnings"]
    B --> D["Dashboard"]
```

| Part | Code |
|---|---|
| Phone position | `receive_location.py`, `location.py` |
| Recorded phone sensors | `telemetry.py` |
| Installation | `profile.py`, `motorcycle_profile.yaml` |
| Vision and motion | `mobile.py`, `tracking.py`, `motion.py`, `haze.py` |
| Sensors | `mcu/avyukt-sensors`, `mcu_sensors.py` |
| Events without network | `queue.py`, `publisher.py` |

## How a stopped vehicle is recognised

A still picture never decides. The program compares how fast the distance shrinks with the bike's own speed: at the same speed the object stands still. Braking and accelerating therefore need no special case.

| Word | Meaning |
|---|---|
| `MOVING` | Moves on its own |
| `STATIONARY_CANDIDATE` | One agreeing decision, or the camera's place was not measured |
| `CONFIRMED_OBSTRUCTION` | Repeated agreeing decisions, in the bike's path, camera measured |
| `STATIONARY_BESIDE_PATH` | Stands still beside the path. No event |
| `UNCERTAIN` | With a reason: `NO_SPEED`, `BIKE_TOO_SLOW`, `TURNING`, `FEW_SAMPLES`, `NOISY`, `SHAPE_CHANGES`, `BORDERLINE` |

Riders see a candidate as "Unconfirmed".

## Conditions on the road

| Condition | What the program does | Evidence |
|---|---|---|
| Accelerating, braking | Uses distance travelled, not time | Simulated |
| Pitch, vibration, potholes | Follows the horizon with optical flow, averages road contact | Simulated |
| **Curves, leaning** | No decision about stopped vehicles above 0.14 g sideways (GPS heading) or 8° lean (phone, if known) | Simulated |
| Slow riding | No decision below 8 m in 3 s. GPS heading ignored below 2.5 m/s | Simulated |
| Camera beside the centre or turned sideways | Corrected up to 0.6 m and 15°. Roll is **not** corrected: turn the mount | Simulated |
| Glare | `UNKNOWN`, with the known cost in fog | Drawn pictures |
| Night | Visibility `UNKNOWN` | Drawn pictures |
| Fog | `REDUCED`, `SEVERE` | Drawn pictures |
| Rain, drops on the lens, shadows, changing road surface, exposure jumps | Nothing special | **NOT_TESTED** |

**Price of the curve rule:** a stopped vehicle in or just after a curve is not reported. A curve of 200 m radius moves the path 4 m sideways at 40 m distance, more than a lane, so "straight ahead" would mean the wrong place. The GPS notices a curve about a second late, so a false report at its start remains possible.

## Time

| Source | Clock | Handling |
|---|---|---|
| Live picture | Arrival at the UNO Q | The delay since the photo is `NOT_MEASURED`. 0.5 s is allowed for in the position's accuracy |
| Live GPS | Phone, UTC | Not used if older than 3 s or from the future. Phone and UNO Q must both set their clocks from the network |
| Recorded video | Time in the file | `--video-starts-at` ties it to the telemetry |
| Recorded sensors | One phone clock | A frame gets the newest value from before it, never a later one |
| Event | UNO Q, UTC | The backend refuses times that make no sense |

## Before the first ride

1. Every camera value in the profile measured ([CAMERA_CALIBRATION.md](./CAMERA_CALIBRATION.md)).
2. Sensors, clocks and links checked ([MOTORCYCLE_SENSOR_CALIBRATION.md](./MOTORCYCLE_SENSOR_CALIBRATION.md)).
3. Power, heat and water settled ([POWER_AND_THERMAL_REQUIREMENTS.md](./POWER_AND_THERMAL_REQUIREMENTS.md)).
4. Nothing hinders steering, mirrors, lights, brakes or the view. Local rules for phones on handlebars checked.
5. First rides on closed ground, recording only. The rider does not look at AVYUKT.

**The mount must hold by itself. A phone or cable that comes loose can cause a crash.**

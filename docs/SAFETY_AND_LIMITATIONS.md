# Safety and Limitations

AVYUKT is a software demonstrator. It does not replace road signs, traffic rules, or a rider's own judgement.

> **No AVYUKT alert never means the road is clear.**

## Not Shown to Work Yet

- **Real-world accuracy is unknown.** There is no labelled real-road footage dataset, so there are no precision, recall, or false-alarm figures. Every threshold is an uncalibrated starting point.
- **Hardware and field integrations not tested:** live phone camera stream (MJPEG/RTSP), Arduino UNO Q (`ABX00162`), BMP280 and BH1750 sensors, the microcontroller sketch and `Bridge` writer, real smartphone GPS/audio/vibration, HTTPS reverse proxy, or outdoor weatherproof operation.

## Visibility Analysis

- Produces **relative classes only** (`CLEAR`, `REDUCED`, `SEVERE`, `UNKNOWN`), never visibility distance in metres.
- Requires a clear-weather reference image for each fixed camera position; re-run `setup_node` whenever the camera moves.
- Checked only with evenly drawn synthetic fog; real fog is thicker farther away.
- Rain, dust, haze, or smoke can look like fog. At night the daytime reference does not apply and output becomes `UNKNOWN`.
- **Glare, motorcycle camera:** a large glow from lamps or a low sun gives `UNKNOWN`. In 80 drawn clear-weather glare pictures, 5 were still called `SEVERE` and 14 `REDUCED`. In real fog the same glow hides the fog: 16 of 30 drawn pictures were still `SEVERE`, 29 of 30 without this check. Real glare is untested.
- In dense fog, a white vehicle about 8 m ahead hides most of the road, and the result is `REDUCED` instead of `SEVERE`.
- **Curves, motorcycle camera:** stopped vehicles are not reported while the bike turns (above 0.14 g sideways). The GPS notices a curve about a second late.
- **Unmeasured camera:** hazards stay unconfirmed, and riders see them without a full alert.
- Fog forming within seconds can resemble a covered/low-detail lens and report `UNKNOWN`.

## Stationary Obstructions

- `YOLOX-nano` detects only trained COCO classes (`person`, `bicycle`, `car`, `motorcycle`, `bus`, `truck`, `cat`, `dog`, `horse`, `sheep`, `cow`). **It cannot detect rocks, fallen trees, potholes, or general road debris.**
- Confirmation takes 15 s by default. Three or more stopped vehicles in the lane are treated as a possible queue and suppressed; 1–2 vehicles stopped at a red light can trigger.
- Obstruction detection pauses when severe fog causes `LOW_DETAIL` so hidden hazards expire rather than clearing falsely.
- Confidence scores are heuristic values (detector score × hit rate), not calibrated probabilities.

## Matching and Rider Warnings

- Uses straight-line distance and compass bearing with **no road map**. Parallel service roads, flyovers, and sharp bends can produce false or missing warnings.
- The rider web page must stay open with the screen on. Mobile browsers pause background tabs; a native app would be more reliable.
- The server knows it returned a hazard, not that the rider actually saw or heard the alert.

## Security and Privacy

- Use **HTTPS via a reverse proxy** outside a private test network; the backend itself speaks plain HTTP.
- Behind a reverse proxy, all riders share one IP rate-limit bucket unless the proxy forwards the client address cleanly.
- Rider coordinates are sent via `POST`, excluded from validation error messages, and never stored. Events expire and are deleted after 7 days. The edge node does not store video. Camera URLs are redacted in logs.
- Never stage a hazard on a public road, and never handle a phone while riding.

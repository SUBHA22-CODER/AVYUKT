# Live camera validation

2026-12-25. **No real phone camera has been connected yet.**

| Item | Status | |
|---|---|---|
| Pictures from the real phone | BLOCKED | Needs IP Webcam on the phone, then `scripts/connect_phone.py` |
| Position, speed and heading from the real phone | BLOCKED | Needs GPSLogger |
| Live camera processed on the UNO Q | BLOCKED | Load tests are locked |
| The same path with a pretend phone, on the laptop | VERIFIED as SIMULATION | 6 of 6, including lost and returning positions |
| Dashboard on the laptop | VERIFIED | `/console` on port 8010, PostgreSQL, renewed every 2 s, no page errors at 390 and 1366 pixels width |
| Dashboard from another device on the hotspot | VERIFIED | Opened from the UNO Q; without the token 401 |
| Dashboard on the Android phone | NOT_VERIFIED | The owner has to open it |

The dashboard keeps LIVE, RECORDED REPLAY and SIMULATION apart and names the computer that did the work. At this time only a recorded video and a drawn ride run, both on the laptop.

GPS formats read by the code: live as JSON with `lat`, `lon`, `acc`, `spd`, `dir`, `time`; recorded as GPSLogger's CSV with the columns `time`, `lat`, `lon`, `accuracy`, `bearing`, `speed`. Steps: [PHONE_SETUP.md](../../docs/PHONE_SETUP.md).

# Demonstration guide

**Everything in this demonstration is SIMULATED:** a drawn road, a pasted vehicle photo, drawn fog and made-up riders. The programs are the real ones. It needs no Docker, no board and no phone.

## Before

Install as in the [README](../README.md#10-installation-instructions). `models/yolox_nano.onnx` and `samples/dog.jpg` must be present. The demos use ports 8010, 8020 and 8040. They stay away from 8000, which other programs often use.

## Automatic check, about two minutes

```powershell
.venv\Scripts\python scripts/run_demo.py          # roadside camera, 8 checks
.venv\Scripts\python scripts/run_mobile_demo.py   # motorcycle camera, 8 checks
.venv\Scripts\python scripts/run_phone.py --rehearse   # pretend phone over the network, 6 checks
```

They may run at the same time. Each check prints `PASS` or `FAIL`, and the exit code is 0 only if all pass.

## Live, with pages

```powershell
.venv\Scripts\python scripts/run_demo.py --serve
```

1. **Dashboard:** open `http://127.0.0.1:8010/console`. The token is in the file named in the terminal.
2. **Rider:** open `http://127.0.0.1:8010/` and choose *Simulate a ride*.
3. Stop with Ctrl+C. Only the programs it started are stopped.

| Step | Where it can be seen |
|---|---|
| 1 Camera input | Dashboard: camera `ONLINE`, frames per second |
| 2 Visibility | `CLEAR`, then `REDUCED`, then `SEVERE` as the fog thickens |
| 3 and 4 Stopped vehicle | Appears only after it has stood for 15 seconds, not at first sight |
| 5 to 7 Event, backend, database | Active hazards, with their history |
| 8 and 9 Warning decision | An approaching rider is warned; one going the other way is not warned of the vehicle |
| 10 Dashboard | The hazard moves to *closed* when it ends |

## Problems

| Message | Cause |
|---|---|
| `HTTP Error 401` at the start | Another AVYUKT backend already uses the port |
| Camera shows `DISCONNECTED` now and then | With `--serve` the clip starts again when it ends |
| Model or photo not found | See the README, installation |

## With real hardware

> **Not run yet.** The board's part was rehearsed on a laptop with a pretend phone: `run_phone.py --rehearse --split`, 6 of 6 checks. The SSH part is untested.

**Before:** login to the board with a key, sensors verified ([MCU_INTEGRATION.md](./MCU_INTEGRATION.md)), the board's own environment (`testing/vision_board/install.sh`), a 5 V, 3 A supply and cable, the passed load tests ([report](../testing/vision_board/VISION_ON_BOARD_REPORT.md)), and the phone apps ([PHONE_SETUP.md](./PHONE_SETUP.md)).

```powershell
$env:AVYUKT_CAMERA_URL = "http://<user>:<password>@<phone address>:8080/video"
.venv\Scripts\python scripts/run_phone.py --board arduino@<board address>
```

1. The script copies the camera program to `~/avyukt-live` on the board and starts it there. The backend stays on the laptop and is reached through the SSH connection, so nothing else is opened on the laptop.
2. In GPSLogger use the **board's** address: `http://<board address>:8070/location`.
3. Open the dashboard address that is printed. The terminal shows camera, position, visibility, sensors, processing time, CPU and memory as the board reports them. No event is marked as simulated.
4. With PostgreSQL: `docker compose -f compose.test.yml up -d --wait`, then add `--database postgresql://test:test@127.0.0.1:55432/test`.
5. Ctrl+C stops the board's program and the backend. The sensor app keeps running. At 70 °C the board's program stops by itself.

**Showing a hazard safely:** play road footage on a screen in front of the phone. This proves the chain, not the accuracy. A stopped vehicle also needs a speed from the GPS, so it cannot be shown at a desk. Fog can. Do not stage a hazard on a public road.

## The admin website

Double-click `START_AVYUKT.bat`. The admin page opens by itself; paste the token with Ctrl+V. Close the window to stop. The first start takes about a minute longer.

| Page | For |
|---|---|
| `/admin` | Start a ready demonstration or upload a video |
| `/admin/live` | The phone's live picture with boxes |
| `/replay` | What the rider sees. On the phone it follows the video on the admin page |
| `/console` | Operations: cameras, hazards, faults |

**Ready demonstrations**

| | Expected |
|---|---|
| Simulated motorcycle ride | Drawn road. Warning after about 10 s. Drawn trees are sometimes taken for people |
| Real stopped car | Warning after 15 s |
| Real passing traffic | No warning |

The two real ones appear only if their videos are in `clips/public-footage/`. Sources and licences: [report](../testing/vision_board/REAL_ROAD_VIDEO_END_TO_END_REPORT.md).

**Your own video**

- Only a camera that stood still can confirm a hazard: a vehicle must stand in the marked area for 15 s. The video should be at least 30 s long.
- A video from a moving motorcycle shows detections only, because it has no speed.
- Up to 500 MB. The video stays on the laptop and is deleted at the next upload, demonstration or start.
- If the browser cannot play the format, the analysed pictures are shown, about 5 a second.

Position and rider are made up, and the pages say so.

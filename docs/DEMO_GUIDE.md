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
| `/admin` | Dashboard: connect the live camera, upload a recorded video, or start a ready demonstration |
| `/admin/live` | Connect the phone, and its live picture with boxes |
| `/replay` | What the rider sees. On the phone it follows the video on the admin page |
| `/console` | Operations: cameras, hazards, faults |

**Live camera**

1. Start *IP Webcam* on the phone, with a user name and password. Phone and laptop must be on the same Wi-Fi or hotspot.
2. On the laptop click *Connect live camera*, type the address from the app and the same login. Choose *standing still* if the phone rests somewhere.
3. *Disconnect camera* ends it and deletes the last picture.

Connecting works only on the laptop itself (`http://127.0.0.1:...`), so that the password does not cross the Wi-Fi from another device. It is not saved. From the laptop to the phone it travels unencrypted, as with every use of the app: take a password that you use nowhere else.

**Sound.** A tone and a spoken warning, the same one at most every 10 s. Browsers allow sound only after a click on the page. *Sound is on* turns it off. Next to it, the language can be changed to Hindi if the browser offers a Hindi voice. Such a voice may be an online service that receives the spoken words, never a picture or a position.

**Environment now.** Light, temperature and pressure from the UNO Q's sensors, measured at the board and not in the video. Set the board up once with `scripts/run_dashboard.py --board arduino@ADDRESS`; it needs the SSH key `~/.ssh/avyukt_uno_q` and a known host key.

| Light | Shown as |
|---|---|
| Below 10 lx | Night |
| 10 to 1000 lx | Dim: dusk or indoor light |
| From 1000 lx | Day |

These limits are chosen, not calibrated. A hand over the sensor makes "Night", a torch "Day". The readings do not influence the hazard detection. After the board loses power, the app `avyukt-sensors` must be started again in Arduino App Lab. Until then the panel shows no values.

**Ready demonstrations**

| | Expected |
|---|---|
| Simulated motorcycle ride | Drawn road. Warning after about 10 s. Drawn trees are sometimes taken for people |
| Real stopped car | Warning after 15 s |
| Real passing traffic | No warning |
| Real night ride | Pink *Caution: ... close ahead* warnings for this rider: people, a dog, motorcycles, a parked three-wheeler (called "car"). "No hazards reported" for other riders is right |

The real ones appear only if their videos are on this computer: `clips/public-footage/` and, for the night ride, `video clips/`. Sources and licences: [report](../testing/vision_board/REAL_ROAD_VIDEO_END_TO_END_REPORT.md).

**Your own video**

- Only a camera that stood still can confirm a hazard: a vehicle must stand in the marked area for 15 s. The video should be at least 30 s long.
- A video from a moving motorcycle cannot confirm a hazard, because it has no speed. The page warns this rider instead, *Caution: person close ahead*: something large in the middle of the picture. That is experimental, makes no hazard event and warns no other rider.
- Up to 500 MB. The video stays on the laptop and is deleted at the next upload, demonstration or start.
- If the browser cannot play the format, the analysed pictures are shown, about 5 a second.

Position and rider are made up, and the pages say so.

## Five minutes for judges

Before: plug in the laptop, close other programs, double-click `START_AVYUKT.bat`, sign in, and play each demonstration once. Open `/replay` on the phone.

1. **The problem (30 s).** "A rider cannot see a stopped vehicle behind a bend or in the dark. AVYUKT lets one camera warn the riders who come next."
2. **Simulated motorcycle ride (1 min).** "This is a drawn road, so we know the truth. The car is found, confirmed, stored by the server, and only the rider coming up behind is warned." Point at the five boxes, then change the rider to *On the other side of the road*: no warning.
3. **Real stopped car (1 min).** "Real footage. It waits 15 seconds, so that a short stop gives no false alarm." Show the phone, and the road picture *Who gets the warning*: three simulated riders, one warning.
4. **Real passing traffic (30 s).** "Moving and parked cars give no warning."
5. **Real night ride (1 min).** "A real night ride. It finds people and vehicles and warns this rider of what is close ahead. To warn others it also needs GPS and speed, so it honestly says that it cannot confirm."
6. **Live camera, if you tested it before (1 min).** Point the phone at a screen that plays road footage, and say so.
7. **See the difference (1 min).** Open the page, press *Start the ride*. Cover the light sensor of the UNO Q and press *Use the light measured now*: less light, less sight. "This is calculated with assumed values. It shows why an early warning matters."
8. **What is next (30 s).** The live camera with GPS on a motorcycle, the detection on the UNO Q, and measuring the accuracy.

**Likely questions**

| Question | Answer |
|---|---|
| How accurate is it? | Not measured yet. We have no labelled Indian road videos. |
| Does it run on the UNO Q? | Short detection runs did, and both sensors were read on it. Today's demonstration runs on the laptop. |
| Is the "close ahead" warning reliable? | It is experimental. It judges size and place in the picture only. It can miss something or use the wrong name: in our night video one motorcycle with glaring headlights is called "car". |
| What do the sensors do? | They show the conditions at the board, live. They do not decide about hazards yet. |
| Are GPS and rider real? | No, simulated, and the page says so. |
| What does it not see? | Potholes, rocks and fallen trees. The model knows people, animals and vehicles. |

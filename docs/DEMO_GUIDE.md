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

Not demonstrated yet. The order is: scanner, sensor app ([MCU_INTEGRATION.md](./MCU_INTEGRATION.md)), phone stream ([PHONE_SETUP.md](./PHONE_SETUP.md)), then the node on the board. Do not stage a hazard on a public road.

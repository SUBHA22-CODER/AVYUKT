# Hardware verification report

**The current status of every component is in [testing/test_summary.md](../testing/test_summary.md)**, with readings and logs. In short, on 2026-12-24: board, microcontroller and I²C work, both sensors deliver real readings, and camera, phone and supply voltage are not tested.

## What cannot be verified

- **BH1750 chip identity.** The chip has no identity register. Its address and a value that follows the light are the only evidence.
- **Voltage and current**, without a meter. The board can only show its own messages and unexpected restarts.

## Tests that are ready

Each line becomes possible once the login works. Results go into the table above.

| Test | Command | Passes if |
|---|---|---|
| Board, storage, heat, restarts, software, backups | `ssh -i KEY arduino@BOARD 'sh -s' < scripts/board/audit.sh` (Git Bash; read only) | Every part is readable and shows no power fault |
| I²C scan | Scanner app, after the firmware checks | Expected addresses appear |
| BMP280, BH1750 | `python3 -m avyukt_edge.check_sensors --file …/sensors.json --seconds 60` | At least 5 fresh, plausible readings each, not simulated |
| Values follow the world | Warm the BMP280 with a finger, cover the BH1750, during the test above | Temperature rises, light falls |
| Restart of the microcontroller | Restart the sensor app during the test | Readings return without help |
| Phone camera | `check_camera --seconds 60`, then switch the stream off and on | Health returns to `ONLINE` |
| Everything | `scripts/run_phone.py --board arduino@BOARD` | See [DEMO_GUIDE.md](./DEMO_GUIDE.md) |

Test logs and sensor reports are in [testing/](../testing/test_summary.md).

Pulling out a sensor wire is not needed: stopping the sensor app shows how lost readings are handled.

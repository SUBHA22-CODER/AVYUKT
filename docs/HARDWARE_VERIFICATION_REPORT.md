# Hardware verification report

**2026-12-24. The hardware is not verified.** The board refuses the login (`Permission denied (publickey,password)`), so nothing on it could be read today. No reading below is invented. Simulated tests are not counted.

| Component | Test | Result | Evidence | Status |
|---|---|---|---|---|
| UNO Q | Board access | Answers on Wi-Fi, login refused | 24 Dec: pings 36 to 804 ms; again at 22:20; `SSH-2.0-OpenSSH_10.0p2 Debian-7`; host key the same as on 23 Dec | PARTIALLY_VERIFIED |
| Power | Supply verification | Label and voltage unknown | Reported by the owner as a USB-C wall charger. Nothing measured. The first load test was stopped over the power supply | NOT_TESTED |
| BMP280 | Real readings | None | Wiring reported by the owner | BLOCKED |
| BH1750 | Real readings | None | It is not certain that it is connected | BLOCKED |
| I²C | Actual device scan | Not run | Scanner tested only with a pretend bus on a laptop | BLOCKED |
| MCU | Firmware execution | LED sketch ran | 23 Dec: written, read back and compared; the owner saw LED3 blink. Today's firmware is unknown | PARTIALLY_VERIFIED |
| MCU-Linux | Communication | LED calls worked | 23 Dec: 1,000 of 1,000 calls correct, median 7.1 ms. No sensor message, timeout or restart tested | PARTIALLY_VERIFIED |
| Phone camera | Real frames | None | 24 Dec: nothing answered on port 8080 of the hotspot | NOT_TESTED |
| Phone GPS | Real location | None | | NOT_TESTED |
| Edge | Actual processing | Not on the board | Runs on a laptop only | BLOCKED |
| Backend | Actual event delivery | No event from hardware | Works with simulated events | BLOCKED |
| Rider | Real warning pipeline | No real position or hazard | Works with simulated rides | BLOCKED |

The ping times vary a lot. That is common on a phone hotspot, but the delay should be measured during the camera test.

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

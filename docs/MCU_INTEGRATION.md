# Microcontroller and sensors

> **Status: not hardware-tested.** The Python side is unit-tested. The sketches were compiled for a laptop against a pretend I²C bus. They have **not** been compiled for the UNO Q, flashed, or used with a real sensor.

## The path

```mermaid
flowchart LR
    S["BMP280, BH1750"] -->|"I²C: Wire, D20 SDA, D21 SCL"| M["Microcontroller<br/>avyukt-sensors sketch"]
    M -->|"Arduino Bridge: avyukt_sensors"| P["App container<br/>python/main.py"]
    P -->|"data/sensors.json"| N["Edge node"]
    N -->|heartbeat| B["Backend"] --> D["Dashboard"]
```

- The microcontroller owns the I²C pins. Linux cannot reach these sensors through `/dev/i2c-*`.
- The Bridge is Arduino's own link through its router service. AVYUKT never opens `/dev/ttyHS1`.
- Readings are context for operators. **They never decide a hazard.** BMP280 measures temperature and pressure, BH1750 light. Neither measures fog.

## Message, version 1

Linux asks every 5 seconds. The answer is one line of text:

```
1;<uptime ms>;<BMP280>;<BH1750>
1;93211;76:58:<24 calibration bytes>:<6 data bytes>;23:<2 data bytes>
```

| Field | Values |
|---|---|
| BMP280 | `-` nothing answered. `76:58:wait` just switched on. `76:60:other` a different chip. Otherwise address, chip id, registers `0x88` to `0x9F` and `0xF7` to `0xFC`, in hexadecimal |
| BH1750 | `-` nothing answered. Otherwise address and the two measured bytes |

The sketch sends raw bytes. `edge/avyukt_edge/mcu_sensors.py` checks them and does the maths, and it reproduces the worked example in the BMP280 datasheet.

## When something goes wrong

| Fault | What happens |
|---|---|
| Sensor unplugged or without power | `UNAVAILABLE` at the next reading. Works again by itself when it returns |
| A different chip at the address | Never written to. `UNAVAILABLE`, and the log names the chip id |
| Damaged or unknown message, Bridge timeout | Nothing is written. The last reading becomes `STALE` after 120 s |
| Microcontroller restarted | Logged; readings continue |
| BH1750 never found | Not shown as a fault, because it may not be fitted |
| BH1750 in full sun | Its scale ends at 54,612.5 lx, so this value means "at least" |

No value is ever invented. `simulated` marks readings from `mock_bmp280`.

## Steps on the board

**Each step marked ⚠ needs the owner's approval.** Starting an app replaces the sketch on the microcontroller.

1. ⚠ Run `mcu/avyukt-i2c-scanner` once. Expected: `0x76` or `0x77` (BMP280), `0x23` or `0x5C` (BH1750).
2. On the laptop: `.venv\Scripts\python scripts/make_sensor_app.py --output ..\avyukt-sensors`. This only makes a folder.
3. ⚠ Copy that folder to `~/ArduinoApps/avyukt-sensors` on the board.
4. ⚠ `arduino-app-cli app start --verbose /home/arduino/ArduinoApps/avyukt-sensors`
5. Read only: `cat ~/ArduinoApps/avyukt-sensors/data/sensors.json`. Breathe on the BMP280 and cover the BH1750: the values must change.
6. Set `sensor_file` in the node's settings to that file.

## Going back

- **Proven on 2026-12-23:** `arduino-app-cli app start --no-prepare --verbose /home/arduino/ArduinoApps/avyukt-led-test` installs the LED test.
- `~/avyukt-test/mcu-backup` is **not** a complete firmware backup. `sketch_128k.bin` is the first 128 KB of an older Arduino example, and `loader.bin` is the base firmware. Restoring from them has never been tried.
- Arduino's flashing script compares the base firmware with its own copy and rewrites it only if they differ. A board package update could therefore cause a rewrite.

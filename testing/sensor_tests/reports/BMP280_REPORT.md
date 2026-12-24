# BMP280, temperature and pressure

**Status: PARTIALLY_VERIFIED** (2026-12-24). It measures. Missing: its reaction to warmth, and a comparison with a thermometer.

| Check | Result |
|---|---|
| Address | `0x76` |
| Chip | Accepted as a BMP280. The program refuses every id except `0x58` |
| Temperature | 25.50 to 25.67 °C in 60 s, falling slowly and evenly |
| Pressure | 1015.64 to 1015.68 hPa in 60 s |
| Errors | 0 of 12 readings, one every 5.2 s, together with the BH1750 |
| Start | One reading `starting` after switching on, then `OK` |
| Reaction to a finger | **NOT_TESTED** |
| Accuracy | **NOT_TESTED**, no thermometer |

**Command, on the board:** `python3 -m avyukt_edge.check_sensors --file ~/ArduinoApps/avyukt-sensors/data/sensors.json --seconds 60`. [Later readings](../bmp280/2026-12-24-both-sensors.txt)

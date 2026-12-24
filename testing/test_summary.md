# Test summary, 2026-12-24

**Both sensors deliver real readings, and these reach the backend.** The camera program has not run on the board, and no phone was connected.

## Physical status

| Component | Status | Evidence |
|---|---|---|
| UNO Q Linux | VERIFIED | Login with a key; 36 to 40 °C, 3 GB free memory, no power or heat message |
| MCU | VERIFIED | Two sketches uploaded and running |
| MCU to Linux link | VERIFIED | Sensor readings every 5.2 s without a fault. A restart was not tested |
| I²C | VERIFIED | `0x23` and `0x76` ([report](sensor_tests/reports/I2C_REPORT.md)) |
| BMP280 | PARTIALLY_VERIFIED | 25.5 °C, 1015.7 hPa; reaction not tested ([report](sensor_tests/reports/BMP280_REPORT.md)) |
| BH1750 | PARTIALLY_VERIFIED | 16.7 lx; reaction not tested ([report](sensor_tests/reports/BH1750_REPORT.md)) |
| Both sensors together | VERIFIED | 12 of 12 readings each, at the same times |
| Real readings in the backend | PARTIALLY_VERIFIED | [Values match](system_tests/2026-12-24-sensors-to-backend.txt). The laptop carried them from the board to the node program |
| Camera program on the board | NOT_TESTED | OpenCV and ONNX Runtime are not installed there |
| Smartphone camera and GPS, live | NOT_TESTED | No phone stream was used |
| Real road video, offline | PARTIALLY_VERIFIED | [One night video](footage_tests/README.md), no labels, clear weaknesses |
| Supply voltage | NOT_TESTED | Needs a meter |

## Software on the laptop

These parts really ran, but every video, position and sensor value was **SIMULATED**.

| Component | Status | Evidence |
|---|---|---|
| Backend | VERIFIED | [14 of 14 live checks](system_tests/2026-12-24-running-system.txt) |
| PostgreSQL | VERIFIED | Ready check, stored events. When it was stopped, riders got an error, not "no hazards" |
| Dashboard and rider app | VERIFIED | 38 of 38 browser tests |
| Event pipeline, simulated | VERIFIED | Approaching rider warned, passed rider not |
| Phone path, simulated | VERIFIED | 6 of 6 rehearsal checks with an imitated phone |
| Automated tests | VERIFIED | [938 Python, 30 JavaScript, 0 failed, 0 skipped](system_tests/2026-12-24-regression.txt) |

The first live check gave 13 of 14: the new script asked for a field that does not exist. The script was corrected, not the product.

## Run again

```powershell
.venv\Scripts\python testing/system_tests/check_running_system.py
.venv\Scripts\python testing/hardware_logs/check_board_access.py
.venv\Scripts\python testing/system_tests/check_sensors_reach_backend.py arduino@BOARD
```

# Test summary, 2026-12-24

**Both sensors deliver real readings, and these reach the backend.** The vision part runs on the board, but too slowly. The board lost power once under load. No phone was connected.

## Physical status

| Component | Status | Evidence |
|---|---|---|
| UNO Q Linux | VERIFIED | Login with a key; 36 to 40 °C, 3 GB free memory, no power or heat message |
| MCU | VERIFIED | Two sketches uploaded and running |
| MCU to Linux link | VERIFIED | Sensor readings every 5.2 s without a fault. A restart was not tested |
| I²C | VERIFIED | `0x23` and `0x76` ([report](sensor_tests/reports/I2C_REPORT.md)) |
| BMP280 | PARTIALLY_VERIFIED | 25.5 °C, 1015.7 hPa, 302 of 302 readings good in 26 minutes; reaction not tested ([report](sensor_tests/reports/BMP280_REPORT.md)) |
| BH1750 | PARTIALLY_VERIFIED | 16.7 lx at rest, later changes between 0 and 134 lx; cause not yet confirmed ([report](sensor_tests/reports/BH1750_REPORT.md)) |
| Both sensors together | VERIFIED | 107 of 107 readings each. **Silent after a power loss** until the app is started again ([report](vision_board/SENSOR_VALIDATION_REPORT.md)) |
| Real readings in the backend | PARTIALLY_VERIFIED | [Values match](system_tests/2026-12-24-sensors-to-backend.txt). The laptop carried them from the board to the node program |
| Vision on the board | PARTIALLY_VERIFIED | Runs on a recorded video at 3.8 pictures a second; 5 are planned ([report](vision_board/VISION_ON_BOARD_REPORT.md)) |
| Camera node program on the board | NOT_TESTED | `psutil` 7.2.2 is installed. Waits for the power supply to be checked |
| Smartphone camera and GPS, live | NOT_TESTED | No phone stream was used |
| Real road video, offline | PARTIALLY_VERIFIED | [One night video](footage_tests/README.md), no labels, clear weaknesses |
| Power supply | PARTIALLY_VERIFIED | New charger passed one idle hour; cable, voltage and load not verified, and the earlier power loss is unexplained ([report](vision_board/POWER_VALIDATION_REPORT.md)) |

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

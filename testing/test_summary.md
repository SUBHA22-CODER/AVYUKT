# Test summary, 2026-12-24

**The software works on the laptop with simulated input. No sensor has been tested**, because the board refuses the login.

## Physical status

| Component | Status | Evidence |
|---|---|---|
| UNO Q, reachable | PARTIALLY_VERIFIED | Answers on the network with the known host key. Login refused ([log](hardware_logs/2026-12-24-board-access.txt)) |
| UNO Q Linux | BLOCKED | No login |
| MCU | PARTIALLY_VERIFIED | LED test ran on 23 December. Today's firmware is unknown |
| MCU to Linux link | PARTIALLY_VERIFIED | 1,000 of 1,000 LED calls on 23 December. Not tested today or with sensors |
| I²C | BLOCKED | [Report](sensor_tests/reports/I2C_REPORT.md) |
| BMP280 | BLOCKED | [Report](sensor_tests/reports/BMP280_REPORT.md) |
| BH1750 | BLOCKED | [Report](sensor_tests/reports/BH1750_REPORT.md) |
| Both sensors together, readings in the event pipeline | BLOCKED | Needs the sensors |
| Smartphone camera and GPS | NOT_TESTED | No phone stream was used |
| Event pipeline with hardware | BLOCKED | No event from hardware exists |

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
```

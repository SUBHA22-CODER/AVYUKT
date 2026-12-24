# I²C bus and wiring

**Status: BLOCKED** (2026-12-24, 22:20 +05:30). The board refuses the login, so no scan was run and **no address was detected**.

| Question | Answer |
|---|---|
| Board reachable | Yes. Host key is the known one ([log](../../hardware_logs/2026-12-24-board-access.txt)) |
| Devices found | None looked for |
| Expected | `0x76` or `0x77` (BMP280), `0x23` or `0x5C` (BH1750). No conflict between them is possible |
| Wiring | D20 SDA, D21 SCL, reported by the owner. Not verified, nothing was rewired |

**Bus:** the header pins belong to the microcontroller (`Wire`). Linux cannot reach them, so no Linux bus is scanned.

## Test, once the login works

1. `scripts/board/audit.sh`, read only: power messages, installed packages, present sketch.
2. Recovery audit: compare the board's base firmware with the package's copy. **If they differ, starting any app would rewrite it, and the test stops here.**
3. Run `mcu/avyukt-i2c-scanner` once. Output goes to `testing/sensor_tests/i2c_scan/`.

Verified if both expected addresses answer. Way back: the LED test app, proven on 2026-12-23.

# Vision stress test on the UNO Q

**BLOCKED. No staged test has run on the board.**

| Stage | Status |
|---|---|
| 2 minutes | BLOCKED |
| 5 minutes | BLOCKED, only after 2 minutes passed |
| 10 minutes | BLOCKED, only after 5 minutes passed |

Still missing: the USB-C cable's rating, and the owner present and agreeing to each stage. Idle hour and sensors: done.

An earlier ten-minute run on the old charger ended in a complete loss of power on 2026-12-24. Its cause is [unexplained](VISION_ON_BOARD_REPORT.md#power-and-reliability-audit).

`stage_test.py` is ready. It stops by itself at 70 °C, among other limits. It was tried on the laptop only.

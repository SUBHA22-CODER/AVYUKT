# Power validation

Dates in UTC. The power loss itself is described in the [audit](VISION_ON_BOARD_REPORT.md#power-and-reliability-audit).

| Item | Status | |
|---|---|---|
| One idle hour on the new charger | VERIFIED | Passed, see below |
| Charger | PARTIALLY_VERIFIED | Samsung EP-T2510. The owner read 5 V and 3 A on the label. Not measured |
| USB-C cable, 3 A | NOT_VERIFIED | Rating unknown |
| Voltage and current | NOT_MEASURED | The board has no sensor for them. Needs an inline USB-C meter |
| Supply under load | NOT_VERIFIED | No load test on this charger |
| Cause of the power loss on 2026-12-24, 17:49 | NOT_VERIFIED | **Still unexplained.** The new charger does not explain it |

## The idle hour

2026-12-24, 18:40:19 to 19:40:19. The board had been started on this charger at 18:34.

| | Lowest | Mean | Median | P95 | Highest |
|---|---|---|---|---|---|
| Hottest chip sensor, °C | 35.4 | 35.8 | 35.7 | 36.0 | 42.3 |
| Processor, all cores, % | 0.1 | 0.5 | 0.3 | 0.9 | 43 |
| Memory available, MB | 3024 | 3047 | 3055 | 3068 | 3077 |

- 720 of 720 samples, one every 5 s, longest gap 5 s. Same start number at beginning and end. No kernel message at all.
- Memory available fell by about 40 MB in the hour, the cause was not examined.
- One short peak of 43 % and 42.3 °C, cause not examined. My few read-only logins are part of the measurement.
- The sensor sketch was not running, so the sensors were not read during this hour.
- The laptop's copy stopped for a while, because the laptop lost its Wi-Fi. The board's own record is complete, and the copy was completed later. Both are identical.

**An idle hour does not show that the supply is enough under load.**

[Measurements](../hardware_logs/2026-12-25-idle-samsung.csv), made with `testing/hardware_logs/idle_monitor.py`.

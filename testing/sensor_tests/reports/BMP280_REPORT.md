# BMP280, temperature and pressure

**Status: BLOCKED** (2026-12-24). The board refuses the login. **There is no physical reading.**

| Check | Result | Passes if |
|---|---|---|
| Address | None | `0x76` or `0x77` answers |
| Chip | None | Id register `0xD0` reads `0x58`. `0x60` would be a BME280 |
| Temperature, pressure | None | Plausible for the room and the local height |
| Stability | None | 60 s without a fault. Still air: within about 0.5 °C and 1 hPa |
| Reaction | None | Temperature rises while a finger touches the sensor, then falls |
| Errors | None | No `UNAVAILABLE` or `STALE` |

Limits for stability are this test's own choice, not from the datasheet.

**Command, on the board, after the I²C scan and with the sensor app running:**

```
python3 -m avyukt_edge.check_sensors --file ~/ArduinoApps/avyukt-sensors/data/sensors.json --seconds 60
```

**Simulated only, not evidence for this sensor:** the conversion reproduces the datasheet's example, and faults were tested with a pretend bus.

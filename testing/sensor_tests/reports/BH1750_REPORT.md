# BH1750, light

**Status: BLOCKED** (2026-12-24). The board refuses the login. **There is no physical reading.** It is also not certain that this sensor is connected.

| Check | Result | Passes if |
|---|---|---|
| Address | None | `0x23` or `0x5C` answers |
| Start | None | Accepts its commands and returns two bytes |
| Light | None | Near 0 when covered, higher in the room, higher again under a lamp |
| Stability | None | 60 s of constant light without a fault |

The chip has no identity register. The address together with light values that follow the lamp and the hand is the only evidence.

**Command:** the same as for the BMP280, both sensors are read together:

```
python3 -m avyukt_edge.check_sensors --file ~/ArduinoApps/avyukt-sensors/data/sensors.json --seconds 60
```

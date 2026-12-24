# Power, heat and weather

> **Requirements, not results.** Nothing has been measured. Have the electrical part checked by someone qualified before it is connected to a motorcycle.

## Power

- **From Arduino's documentation:** the UNO Q takes 5 V, 3 A over USB-C, or 7 to 24 V at `VIN`.
- **The present USB-C wall charger is for the desk only.** Its label has not been read yet.
- A motorcycle's supply is nominally 12 V, higher while charging, falls while starting, and carries short spikes. So never connect it directly, although 7 to 24 V looks suitable.

| Needed on the bike | Accept if |
|---|---|
| Converter made for vehicles, with protection against spikes, reversed polarity and overload | Data sheet says so |
| Rated current | At least 3 A for the UNO Q, plus the phone, plus reserve |
| Fuse close to the battery, sized for the cable | Rating in the profile |
| Switched with the ignition | No drain while parked |
| Output measured under full load | 4.75 to 5.25 V at the board |
| Behaviour while starting the engine | No restart of the board in 10 starts |

**Switching off:** power may vanish at any moment. Waiting events are kept in a file and sent after the next start; tests on a laptop killed the program to check this. Whether the board's Linux survives repeated hard power cuts is **NOT_TESTED**.

## Heat

| Part | Check | Stop if |
|---|---|---|
| UNO Q | `scripts/board/audit.sh` before and after 30 minutes of the camera program in its enclosure | The system reports throttling, or the temperature keeps rising |
| Phone | Camera, GPS, hotspot and charging together, in the sun | The phone dims, warns or stops the camera |

Do not charge a hot phone. If the phone fails, the dashboard shows the camera as `DISCONNECTED`, and no new hazards are reported.

## Vibration, water, dust

- USB-C is not a locking plug: fix each cable within 5 cm of both ends and leave a loop at the steering. Turn the handlebar fully both ways.
- Soldered or crimped sensor wires. **A breadboard is for the desk only.**
- UNO Q in a closed enclosure, cable entries pointing down. A closed box also holds heat, so repeat the heat check with it.
- BMP280 needs air but no water, BH1750 a clear window that is measured with it.
- Some phone cameras are damaged by engine vibration. Use a mount with damping, and compare the sharpness of footage over time.

## When something fails

| Failure | Behaviour | Evidence |
|---|---|---|
| No mobile network | Events wait in a file, then are sent once each | Simulated bad networks |
| Phone stream lost | `DISCONNECTED`, reconnects by itself, no old result is shown | Local network stream |
| GPS lost or old | No stopped vehicles reported; fog without position | Simulated |
| Sensor cable loose | `UNAVAILABLE`; the camera continues | Pretend bus |
| UNO Q restarts | The camera program does **not** start by itself yet | **Not implemented** |

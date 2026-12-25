# End-to-end validation

2026-12-25. **AVYUKT is not complete.** The chain from phone camera through the UNO Q to a rider has never run on hardware.

| Link | Status | Where it ran |
|---|---|---|
| Phone camera to camera program | BLOCKED | Only a pretend phone, on the laptop |
| Phone GPS to camera program | BLOCKED | Only a pretend phone, on the laptop |
| Detection on the UNO Q | PARTIALLY_VERIFIED | Short runs with recorded video, old charger |
| BMP280 and BH1750 to the board's Linux | VERIFIED | UNO Q, 107 readings each |
| Both sensors to the running dashboard | NOT_VERIFIED | Not connected to today's dashboard |
| Camera program to backend and PostgreSQL | VERIFIED | Laptop, recorded and drawn video |
| Real footage, fixed camera, to a hazard event and warning | VERIFIED once | Laptop, one stopped car, simulated rider: [report](REAL_ROAD_VIDEO_END_TO_END_REPORT.md) |
| Real footage, motorcycle camera, to a hazard event and warning | FAILED | Laptop, 0 events: same report |
| Dashboard | VERIFIED | Laptop; page also opened from the UNO Q |
| Dashboard on the Android phone | NOT_VERIFIED | |
| Warning to a rider | VERIFIED as SIMULATION | Laptop |
| Start without help after a power loss | FAILED | The sensors stay silent |

Details: [power](POWER_VALIDATION_REPORT.md), [sensors](SENSOR_VALIDATION_REPORT.md), [camera](LIVE_CAMERA_VALIDATION_REPORT.md), [load](VISION_STRESS_TEST_REPORT.md), [vision on the board](VISION_ON_BOARD_REPORT.md).

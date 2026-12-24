# Motorcycle profile

Made by `scripts/profile_report.py` from `config/motorcycle_profile.yaml`. Do not edit here.

**Camera: not ready.** Hazards stay unconfirmed until these are settled:
- camera.height_m: NOT_MEASURED
- camera.offset_m: NOT_MEASURED
- camera.hfov_deg: NOT_MEASURED
- camera.horizon: NOT_MEASURED
- camera.yaw_deg: NOT_MEASURED
- camera.roll_deg: NOT_MEASURED
- camera.orientation: NOT_MEASURED

## MEASURED: 0

None.

## ESTIMATED: 0

None.

## ASSUMED: 0

None.

## NOT_MEASURED: 33

`phone.model`, `phone.length_mm`, `phone.width_mm`, `phone.thickness_mm`, `phone.weight_g`, `mount.type`, `mount.position`, `mount.vibration_damper`, `mount.vibration_rms_mps2`, `mount.weather_protection`, `camera.orientation`, `camera.height_m`, `camera.offset_m`, `camera.to_reference_m`, `camera.hfov_deg`, `camera.horizon`, `camera.pitch_deg`, `camera.yaw_deg`, `camera.roll_deg`, `camera.nearest_road_m`, `camera.delay_s`, `uno_q.position`, `uno_q.enclosure`, `uno_q.cable_to_phone_m`, `uno_q.cable_to_power_m`, `sensors.bmp280_position`, `sensors.bh1750_position`, `sensors.i2c_cable_m`, `power.source`, `power.output_v`, `power.output_a`, `power.fuse_a`, `power.lowest_v_while_starting`

## NOT_VERIFIED on hardware

The evidence is in `docs/HARDWARE_VERIFICATION_REPORT.md`.

- BMP280 readings
- BH1750 readings
- Phone camera stream
- Phone GPS and heading
- Phone motion sensors
- UNO Q running the camera program
- Clock comparison
- Power while riding
- Vibration resistance
- Rain and dust protection

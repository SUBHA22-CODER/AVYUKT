# Camera calibration

> The calculation was tested with simulated cameras: with marks read 1 pixel wrong, it found height within 3 cm and angles within 0.3°. It has not been used with a real phone.

**Why:** distances come from the camera's height, direction and angle of view. The horizon matters most: in simulation, an error of 0.014 (5 of 360 pixels) made up to 19 of 20 oncoming vehicles look stopped, and 0.008 up to 14 of 20. Until all are measured, hazards stay candidates.

**You need:** level ground 20 m long, a tape measure, 12 bright marks, a second person, the engine off.

## Steps

1. Fix the phone **sideways** where it will stay. Hold the bike upright, rider seated, normal tyre pressure and load.
2. Measure from the ground to the middle of the lens: `--height`. Measure how far the lens is right of the bike's centre: `--offset`, left is negative.
3. Draw a line straight ahead of the bike's centre. Put marks 4, 6, 10 and 15 m ahead **of the lens**, each on the line, 1.5 m left and 1.5 m right.
4. Take a picture **in the same app and video mode** as for riding. Zoom, stabilisation and photo mode change the angle of view. Switch digital stabilisation off.
5. Open it in Paint. Point at each mark and note x and y from the lower edge of the window.
6. Calculate, with one `--mark` for each point: metres ahead, metres right, x, y.

```powershell
.venv\Scripts\python scripts/calibrate_camera.py --size 1920x1080 --height <m> --offset <m> --mark 4,-1.5,<x>,<y> --mark 4,0,<x>,<y> ...
```

7. If marks and tape agree, it prints the lines for `config/motorcycle_profile.yaml`. If not, it says so and gives nothing to copy.
8. Roll above 2°: straighten the mount and repeat.
9. Repeat on another day. If the horizon moved by more than 0.005, the mount slips or a mark was misread.

## Also measure

| Value | How |
|---|---|
| `nearest_road_m` | The nearest mark visible above the bike's own parts |
| `to_reference_m` | Lens to front axle along the bike. AVYUKT's distances start at the lens |
| `delay_s` | Film a running clock with hundredths on the laptop, open the live stream beside it and photograph both. The difference is the delay. Average of 10 |
| Start of a recording | Tap the phone firmly while filming its shadow or your hand. The tap is visible in the video and in the accelerometer. `--video-starts-at` = telemetry time of the tap minus video time of the tap |

## Repeat after

A new phone, case, mount, app, video mode, tyre or suspension setting, or a fall.

**Not covered:** lens distortion. Straight lines that look bent near the edge mean the angle of view is too wide for this method.

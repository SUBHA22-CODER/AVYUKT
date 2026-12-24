# Testing with recorded road footage

> This is an **offline replay on a laptop**. It tests the detection on real pictures. It does not test the UNO Q, the phone's live stream or a ride.

## Folder and command

One folder for each ride, outside this repository. Only the video is required.

```
D:\avyukt-footage\ride1\
    ride1.mp4      the original, MP4 or MOV
    gps.csv        optional: GPSLogger's CSV file of the same ride
    labels.csv     optional: what a person saw, see below
```

Video alone, filmed by a passenger. Tests detection and visibility, not stopped vehicles:

```powershell
.venv\Scripts\python scripts/validate_footage.py "D:\avyukt-footage\ride1\ride1.mp4" --mount passenger
```

With GPS and labels. `--video-starts-at` is the time of the first picture, with zone:

```powershell
.venv\Scripts\python scripts/validate_footage.py "D:\avyukt-footage\ride1\ride1.mp4" --mount passenger --telemetry "D:\avyukt-footage\ride1\gps.csv" --video-starts-at "2027-01-10T11:00:01+05:30" --labels "D:\avyukt-footage\ride1\labels.csv"
```

**Finding the start:** at the beginning, before riding, film another phone's clock that shows seconds. Start = time on the clock minus the video's time at that picture. Without it, GPS is refused, because speeds would be matched to the wrong pictures. The date inside the video file is not used: some phones store the end of the recording there.

MP4, MOV, AVI and whatever else OpenCV's FFmpeg reads. Several files may be given. The originals are only read, and compared by checksum before and after. Rotation and uneven frame times are respected.

**Damaged videos:** the program goes on after the damage. A picture stores only what changed since the one before, so everything from the damage to the next intact key frame is left out. The report, the numbers and the frame log give its times, and the annotated video shows a black picture there. The status is then `INCOMPLETE`. Damage that the decoder does not notice cannot be reported.

| Result | Where |
|---|---|
| Report, numbers, event list | `reports/raw_footage_validation.md`, `raw_footage_metrics.json`, `event_timeline.csv`. Earlier ones are moved to `reports/earlier-…` |
| Annotated video, log of every frame | `clips/footage/`. Never committed, because footage can show people and number plates |

## How the phone was held

| `--mount` | Meaning |
|---|---|
| `passenger` | Held by a passenger. **An early visual check only.** It says nothing about the camera on the motorcycle |
| `motorcycle` | Fixed to the bike. Needs `--profile config/motorcycle_profile.yaml`. Results go to their own folder, `reports/motorcycle_mounted/` |
| `stand` | Stood still, with `--camera fixed` |
| `drawn` | Simulated pictures |

Unless every camera value was measured, the report says *ASSUMED*, and every hazard stays a candidate.

## Which footage

- **Moving camera** (default): film sideways, at a steady height, with the horizon in the picture. `--height`, `--horizon` and `--hfov` describe the camera.
- **Speed is needed to tell stopped from moving vehicles.** Without `--telemetry` or `--location`, a moving video tests detection and visibility only. `--telemetry` takes the CSV file of GPSLogger, or one JSON object per line with GPS, accelerometer, gyroscope and orientation; that format is at the top of `edge/avyukt_edge/telemetry.py`. `--location` takes positions only, a list of `{"t": seconds from the start, "latitude", "longitude", "accuracy_m", "speed_mps", "heading_deg"}`.
- **`--camera fixed`**: the camera stood still, for example on a tripod. A vehicle that stays 5 seconds becomes a candidate. Without a marked lane it stays a candidate. Visibility needs `--reference`, or it is `UNKNOWN`.

Do not film while riding with a phone in the hand, and do not stop where it is dangerous.

## Labels

Without labels made by a person, the report gives no accuracy. For a moving camera, stopped vehicles are only scored if the speed was also known for 90% of the pictures. Otherwise the report says `NOT MEASURED`. A label file is a CSV:

```
video,start_s,end_s,kind,value
ride.mp4,0,40,scenario,normal_daytime
ride.mp4,0,40,visibility,CLEAR
ride.mp4,12,18,stationary,car
```

| Kind | Value |
|---|---|
| `visibility` | `CLEAR`, `REDUCED`, `SEVERE` |
| `stationary` | What stands in or beside the lane. Once a video has such a row, **all** its stopped vehicles must be listed, because every other event counts as false. `none` if there are none |
| `scenario` | `normal_daytime`, `heavy_traffic`, `parked_vehicles`, `stationary_obstruction`, `shadows`, `sun_or_glare`, `low_light`, `motion_blur`, `reduced_visibility` |

Write the labels before looking at the annotated video, or it will influence them. A scenario without a label is `NOT TESTED`.

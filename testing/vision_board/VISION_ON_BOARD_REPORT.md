# Can the UNO Q run AVYUKT's vision?

**Status: PARTIALLY_VERIFIED** (2026-12-24). It runs and finds almost the same as the laptop, but **too slowly for the planned 5 pictures a second**. A ten-minute run was not completed: the board lost power after about 5 minutes. No live camera was used.

## Installation

| | |
|---|---|
| Board | ARM64, 4 cores at 2.0 GHz, 3.7 GB RAM, Debian 13, glibc 2.41, Python 3.13.5 |
| Packages | numpy 2.4.6, opencv-python-headless 5.1.0.95, onnxruntime 1.32.0, the same as on the laptop. ONNX Runtime brought flatbuffers 26.12.11, packaging 26.4, protobuf 7.37.1 |
| Place | `~/avyukt-vision/venv`, 224 MB. No system change: package list identical before and after |
| How | Files downloaded on the laptop and checked by [checksum](wheels.sha256), then [install.sh](install.sh). [Log](2026-12-24-install.txt) |
| Import tests | All three passed |
| Firmware backup | Checksum still correct |

**Added later the same day: psutil 7.2.2**, the laptop's version, which the camera **node program** needs. Only this package was added, without network or dependencies: [install_psutil.sh](install_psutil.sh), [checksum](psutil.sha256), [log](2026-12-24-psutil.txt). The interpreter belongs to the separate environment, the other packages and the system are unchanged. Its processor and memory values were compared with the kernel's for 5 s, without load, see the end of the log.

The measurements below were made before that, with the vision part alone. **The complete node program has not run on the board.**

## Speed, with the real night video (478×850)

| Variant | Detector, median | Whole pipeline, median | P95 | Memory |
|---|---|---|---|---|
| **OpenCV** | 165 ms | **225 ms** | 254 ms | 108 MB |
| ONNX Runtime, 4 threads | 178 ms | 241 ms | 275 ms | 141 MB |
| ONNX Runtime, 2 threads | 261 ms | 320 ms | 350 ms | 139 MB |

| Real time, single JPEG pictures | Reached | Behind at the end |
|---|---|---|
| 5 a second | 3.8 a second | 13 s |
| 4 a second | 3.8 a second | 3.8 s |

The processor used about 2.8 of 4 cores. The hottest sensor rose from 43 to 57 °C over the short runs, without slowing down. **Whether the heat settles is unknown**, because the long run failed.

**What slowness costs, simulated:** stopped vehicles reported in 34 of 36 rides at 5 pictures a second, 31 at 4, **19 at 3**, 8 at 2. No false reports ([log](2026-12-24-picture-rate.txt)).

## Same results as the laptop?

Same video, 190 pictures: 175 detections found by both, 10 only by the laptop, 6 only by the board, all of these with scores below 0.48. Score difference: median 0.013. The cause was not examined. This compares two machines and says nothing about accuracy.

## The restart

| Seen | |
|---|---|
| When | About 5 minutes into the run at 3 pictures a second, one minute after three short full-load runs |
| Log | Stops without a shutdown. The file system was repaired at the next start |
| Clock | Began again at zero, which fits a loss of power |
| Earlier starts | They look the same, so the log cannot tell a pulled plug from a weak supply |

**No more load tests until the supply is known.** Two short runs (91 s together) had already been made before the restart was noticed.

## Repeat

`measure.sh` and `realtime.sh` on the board, `compare.py` and `picture_rate.py` on the laptop.

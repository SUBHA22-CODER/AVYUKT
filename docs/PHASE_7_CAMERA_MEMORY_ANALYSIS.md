# Phase 7: why the camera program reserves about 480 MB (laptop)

24 December 2026, commit `adde8dc`. A reading-only investigation: the camera program, the model and the board were **not** run. The figures come from samples already recorded in [phase7-memory-b.json](evidence/phase7-memory-b.json).

## Short answer

- **About 84 % of it (403 of 480 MB) fits one cause: OpenBLAS**, the mathematics library inside numpy. By its source code it reserves 33.6 MB for every logical processor on Windows. This laptop has 12.
- These areas seem to be hardly used: private memory is far above RAM in use.
- It is a fixed amount reserved at the start, **not evidence of a leak**. The camera pictures, the queue and the model are small beside it.
- On the UNO Q, with 4 cores and Linux, the same cause should matter much less. **This is unverified: a prediction, not a measurement.**
- **How much memory ONNX Runtime needs is unknown.** The board would use it, but it was not part of the recorded run.
- No change is needed now. One setting is worth trying later (see Recommendations).

This explanation has not been tested by switching the cause off, because that means running a program. It rests on the source code, the installed library file and the recorded figures, which agree.

## What is verified and what is not

| Statement | Status | Basis |
|---|---|---|
| Private memory about 480 MB, RAM in use about 89 MB, practically flat after the start | **Verified** | Recorded samples |
| The installed library asks Windows for areas of 33,554,432 bytes, reserved and committed at once | **Verified** | Machine code of the installed file: size `0x2000000` and flags `0x3000` go straight into its call of `VirtualAlloc` |
| This laptop has 12 logical processors | **Verified** | Asked from Windows |
| No setting in our code limits the number of threads | **Verified** | Search of the code |
| ONNX Runtime was not used in the recorded run | **Verified** | Settings and code |
| One helper thread per processor less one, each taking an area at its start | **Verified in the public source only** | Not observed in the running program |
| 12 areas, 403 MB, 84 % of the total | **Estimate** | Calculated from the lines above; fits the samples |
| `np.polyfit` causes the jump after 4 s | **Estimate** | Time and size fit |
| Sizes of all other parts | **Estimate** | Calculated, or what is left over |
| Effect of `OPENBLAS_NUM_THREADS=1` | **Prediction** | Not tried |
| Everything about Linux and the UNO Q | **Unverified prediction** | Source code only, nothing was run |
| Memory use of ONNX Runtime | **Unknown** | Never measured in this work |

## Four kinds of memory

| Word | Meaning | Camera program |
|---|---|---|
| Virtual | Addresses set aside. Costs nothing by itself | Not recorded |
| Private (committed) | Windows has promised to provide it, in RAM or in the page file. Counts even if never used | about 480 MB |
| RAM in use (resident) | What is in RAM now, including parts shared with other programs | about 89 MB |
| Leak | Memory that keeps growing with work or time and is never given back | No evidence |

Private memory is not harmless on Windows: it uses up the computer's limit for promised memory. It does not fill the RAM.

## What the recorded samples show

| Moment | Private | RAM in use | Change in private | Reading |
|---|---|---|---|---|
| First sample, right after loading | 420.25 MB | 60.37 MB | | **88 % is there around the first picture** |
| After 1 s | 446.77 MB | 89.96 MB | +26.5 MB | RAM grew as much: really used |
| After 3 s | 444.38 MB | 87.90 MB | -2.4 MB | |
| After 4 s | 478.06 MB | 88.24 MB | **+33.7 MB** | RAM grew by only 0.3 MB: reserved, not used |
| End, 9,000 pictures | 479.53 MB | 89.05 MB | +1.5 MB in 466 s | Practically flat |

The camera program had already started its work when the first sample was taken, so that sample may include part of a first picture.

## The main cause: OpenBLAS

1. **When numpy loads, OpenBLAS starts one helper thread per logical processor, less one.** `blas_server_win32.c` (version 0.3.31), `blas_thread_init`: `for(i = 0; i < blas_cpu_number - 1; i++)` with `CreateThread`. `blas_cpu_number` is the number of processors Windows reports (`GetSystemInfo`), unless a setting such as `OPENBLAS_NUM_THREADS` gives fewer. numpy's own build information (`numpy/__config__.py`) gives 24 as the most this build uses. Here that makes 11 threads.
2. **Each helper takes one area at once, before it has any work.** Same file, start of `blas_thread_server`: `buffer = blas_memory_alloc(2);`
3. **On Windows the area is promised at once, not only addressed.** `memory.c`, `alloc_windows`: `VirtualAlloc(address, BUFFER_SIZE, MEM_RESERVE | MEM_COMMIT, PAGE_READWRITE)`.
4. **An area has 33,554,432 bytes (33.6 MB).** In the installed file `numpy.libs/libscipy_openblas64_….dll` this number is loaded as the size directly before its only direct call of `VirtualAlloc`. It agrees with `BUFFERSIZE=20` in the public build scripts.
5. **The main thread takes a twelfth area when it first needs one.** That is the jump of 33.7 MB. In our code the likely trigger is `np.polyfit` in `edge/avyukt_edge/visibility.py:235`, which first runs after 8 seconds of video history (`trend_min_s`, line 51), at about picture 45. The trial with only 40 pictures did not show the jump.

| Sum | MB |
|---|---|
| 11 helper areas at the start | 369.1 |
| Everything else at the start (420.25 less 369.1) | 51.2 |
| Twelfth area | 33.6 |
| **All OpenBLAS areas** | **402.7** |
| **Everything else at the end** (479.53 less 402.7) | **76.9** |

The remainder is believable: the backend, which loads neither numpy nor OpenCV, needs about 44 MB private.

No thread setting is given anywhere in `edge/`: neither `OPENBLAS_NUM_THREADS` nor `cv2.setNumThreads`. The only place in the project that sets them is `scripts/evaluate_vision.py:19` and `:94`.

## The other parts are small (estimates)

Sizes marked "calculated" follow from the picture size and the number type. Code references are inside `edge/avyukt_edge/`.

| Part | Size | Kind | Code |
|---|---|---|---|
| One picture of the drawn clip, 640 × 360 | 0.7 MB, calculated | Replaced each time | `camera/reader.py:31` |
| Largest picture kept, 1280 × 720 | 2.8 MB, calculated | Replaced each time | `camera/config.py:50` (`max_width`) |
| Picture queue, at most 4 | up to 11 MB at 1280 × 720, calculated | Bounded, oldest is dropped | `camera/frames.py:38`. **Not used in part B** |
| Model file YOLOX nano | 3.7 MB on disk | Kept | `detection.py:51` |
| Model input 416 × 416 | 2.1 MB, calculated | Replaced each time | `detection.py:107` |
| Model output 3,549 × 85 | 1.2 MB, calculated | Replaced each time | `detection.py:110` |
| OpenCV's working areas for the model, first pictures and threads | at most about 27 MB together, from the samples | Kept and reused | `detection.py:55` |
| Visibility history | 6 and 20 s of three and two numbers | Bounded by time | `visibility.py:151` |
| Processing times, tracks | 200 and 60 entries | Bounded by number | `node.py:151`, `tracking.py:33` |
| OpenCV library, writable part | 1.8 MB, plus 8.6 MB for its video part | Kept | read from the file headers |

**ONNX Runtime had no part in this.** The default is `detector_runtime = "opencv"` (`node.py:77`), and `onnxruntime` is imported only when chosen (`detection.py:62`). The figures above therefore say nothing about ONNX Runtime, **which is what the UNO Q would use. Its memory use is unknown.** Our settings limit it to 2 threads (`detection.py:65`) and leave its memory arena, which keeps freed memory for reuse, at its default.

## Likely causes, ranked

| Rank | Cause | Share | Confidence | Why |
|---|---|---|---|---|
| 1 | OpenBLAS areas, one per logical processor | about 403 MB | **High** | Source, installed file, size of the jump and the sum agree. Not yet tested by switching it off |
| 2 | Python with the loaded libraries, model and reference | about 51 MB | Medium | What is left over; not split further |
| 3 | OpenCV's working areas after the first pictures | about 26 MB | Medium | Time of the rise, and RAM rose equally; not split further |
| 4 | Camera pictures and queue | a few MB | High that it is small | Calculated from the sizes; the queue is bounded |
| 5 | A leak | none seen | See below | |

**Does the model or a thread setting cause it?** Probably not the model: it was already loaded at the first sample and is part of the 51 MB that are left over, but it was not measured alone. The likely cause is a missing thread setting: OpenBLAS uses every processor unless told otherwise.

## Is there a leak?

**No evidence of one.** From the end of batch 3 to batch 10 (6,300 pictures) private memory rose 0.85 MB, and it stayed between 479.5 and 479.7 MB at the end of every batch from the fourth on. The history lists in the code are bounded.

This does not prove that there is none. Growth tied to time, the camera connection, sending events and ONNX Runtime were not covered. The 30-minute run is still **NOT COMPLETED**.

## Expected or concerning?

| Where | Judgement |
|---|---|
| This laptop | **Expected and harmless in practice.** Wasteful, but fixed and nearly unused |
| `scripts/check_memory_work.py` | **A weakness of the check.** Its 500 MB limit is on private memory. On a computer with 13 or more logical processors the program would probably pass it without any fault, and the check would stop |
| UNO Q | **Unverified.** Probably not a concern as far as OpenBLAS goes; ONNX Runtime is unknown |

### Compared with the UNO Q: UNVERIFIED

Nothing in this section was measured on the board or on any Linux computer.

An earlier session recorded 4 cores and about 3.7 GB of RAM ([audit report](AUDIT_REPORT.md), section 8). A 2 GB version of the board exists too.

| | This laptop | UNO Q, unverified prediction |
|---|---|---|
| Logical processors | 12 | 4 |
| OpenBLAS areas | 12 × 33.6 = 403 MB | 4 or 5 × 33.6 = 134 to 168 MB of addresses |
| How they are taken | Promised at once (`VirtualAlloc` with `MEM_COMMIT`) | `mmap` in `memory.c`: Linux normally gives RAM only to the parts that are used |
| Effect on RAM | Small | Probably small |

This assumes that numpy on the board brings the same kind of OpenBLAS, with 33.6 MB areas. **Which numpy and mathematics library the board has was not checked.** If RAM use were about the laptop's 89 MB, it would be about 2 % of 3.7 GB, or 4 % of 2 GB. But that figure is from Windows and from OpenCV's own model runtime. With ONNX Runtime it is unknown, and the system and other programs come on top. The number to watch on the board is RAM in use, not private memory.

## Recommendations

Nothing here was carried out.

1. **No change to the application now.** Nothing is broken.
2. **Try `OPENBLAS_NUM_THREADS=1` when the program is started**, on the laptop first, with separate approval. It must be set before numpy loads, so it belongs in the start command, not in the code. Expected: about 369 MB less private memory, that is about 110 MB instead of 480 MB, with almost the same RAM. The program does only very small calculations of this kind, so it should not become slower, but detections and time per picture must be compared before and after. If it helps, it also avoids idle threads on the board.
3. **Judge the check by growth, or raise its limit on computers with many processors.** Only if it is to be used elsewhere.
4. **Do not reduce picture size, queue or model to save memory.** They are not the cause, and it could cost detection quality.

## To measure later on the UNO Q

Each board step needs its own approval, and testing is paused until the power arrangement is settled (ADR-010).

1. The version, RAM size and free memory of the board before anything is started.
2. Which numpy, and which mathematics library with how many threads.
3. RAM in use of the camera program: after loading, after the first picture, after 5 minutes and at the end. On Linux read `VmRSS`, `RssAnon` and `VmSwap` in `/proc/<id>/status`, and `Pss` in `smaps_rollup`. `VmSize` alone is misleading.
4. The same with **ONNX Runtime**, with 1 and 2 threads.
5. With and without `OPENBLAS_NUM_THREADS=1`: memory, time per picture and identical detections.
6. With a camera connection, at the largest picture size.
7. Free memory of the whole board, stopping below 500 MB as planned (criterion 8.3).
8. Growth over 30 minutes, which has not been completed on the laptop either.

## Limits of this analysis

- One recorded run and one trial with 40 pictures, on one laptop.
- The cause was not confirmed by an experiment. That needs one short start of the program with the setting from recommendation 2.
- The OpenBLAS source was read at the public tag `v0.3.31`; numpy's build information names `0.3.31.188.0` for the installed one. The size of an area was checked in the installed file itself. The build scripts were read at their current state, which may be newer than the installed build.
- "Everything else" is a remainder, not a measurement of single parts.

Sources: OpenBLAS [memory.c](https://github.com/OpenMathLib/OpenBLAS/blob/v0.3.31/driver/others/memory.c), [blas_server_win32.c](https://github.com/OpenMathLib/OpenBLAS/blob/v0.3.31/driver/others/blas_server_win32.c), [blas_server.c](https://github.com/OpenMathLib/OpenBLAS/blob/v0.3.31/driver/others/blas_server.c); [build scripts of the library in numpy](https://github.com/MacPython/openblas-libs/tree/main/tools).

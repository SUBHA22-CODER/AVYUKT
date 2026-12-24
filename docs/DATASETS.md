# Dataset Review

- **Date:** 2026-12-24
- **Nothing here has been downloaded or used for training.**

## Can AVYUKT detect debris?

No. The current model knows 80 everyday object classes. Fallen trees, rocks and cargo are not among them.

| Hazard | Usable public data found? |
|---|---|
| Lost cargo and small objects | **Some.** Lost and Found has about 2,100 labelled frames, filmed from a car. Non-commercial use only, and its original site is offline |
| Fallen trees | **No.** Nothing suitable was found |
| Rocks and landslides | **No.** Nothing suitable was found |
| Potholes (not currently planned) | **Probably.** RDD2022 has 47,420 images from six countries including India |

Debris detection therefore needs its own pictures. Until such a model is trained and measured, AVYUKT must not claim it. The search was short, so a suitable dataset may have been missed.

## Datasets

| Dataset | Useful for | Licence | Concern |
|---|---|---|---|
| [KITTI](https://www.cvlibs.net/datasets/kitti/) | Stopped and moving vehicles, with true speed and distance | CC BY-NC-SA 3.0 | Registration required; German roads; daytime |
| [IDD](https://idd.insaan.iiit.ac.in/) | Vehicles on Indian roads | Shown only when downloading | Single images; must be read before use |
| [ACDC](https://acdc.vision.ee.ethz.ch/) | Fog, night, rain (about 4,000 images) | **Not confirmed** | Check before use |
| [RDD2022](https://figshare.com/articles/dataset/RDD2022_-_The_multi-national_Road_Damage_Dataset_released_through_CRDDC_2022/21431547) | Potholes | **None stated** on its official page | 13 GB; ask the authors |
| [Lost and Found](https://arxiv.org/abs/1609.04653) | Small objects on the road | Non-commercial, no redistribution | Only an unofficial copy remains |
| [RoadObstacle21](https://segmentmeifyoucan.com/datasets) | Testing obstacle detection | **None stated** | 327 test images |

Non-commercial data must not be used for a model that will be sold.

## If debris detection is wanted

1. Collect about 300 to 500 pictures per hazard on local roads, plus normal roads without hazards. These numbers are a starting estimate.
2. Blur faces and number plates before sharing pictures.
3. Label them, and keep whole locations apart for testing.
4. Train the same small model, so that it still fits the board.
5. Report results on the separate locations before switching it on.

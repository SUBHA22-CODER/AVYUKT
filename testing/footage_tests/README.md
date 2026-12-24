# Real road footage

Command and folder structure: [FOOTAGE_VALIDATION.md](../../docs/FOOTAGE_VALIDATION.md). Videos never belong in Git.

## 2026-12-24, night, held by a passenger

38 s, 478×850, upright, 30 pictures a second, a copy sent through WhatsApp. No GPS, no labels. Normal settings, offline on a laptop. Full numbers: [report](../../reports/raw_footage_validation.md). **Accuracy was not measured.** One person's look at some pictures found:

| Seen | Meaning |
|---|---|
| All 1,136 pictures read, no damage, 59.8 ms each | The program handles a real phone video |
| Persons, a dog and vehicles found; something found in 117 of 190 pictures | Detection works partly at night |
| **Motorcycles with headlights very close (10.8 s, 30.4 s) and a cycle rickshaw (30.4 s) not found** | Serious weakness at night. The detector has no class for rickshaws |
| Three-wheeler called `car`, rickshaw at 27.0 s called `person` | Expected with this model's classes |
| Visibility `UNKNOWN` in 170 of 190, mostly `TOO_DARK` | Intended at night |
| **Visibility `CLEAR` in 20 dark pictures under street lamps** | Doubtful: the method was made for daylight |
| **Camera `ONLINE` during most of the last 2.6 s, which are almost black** | The warning `UNDEREXPOSED` came only at 37.6 s |
| 0 events, 366 sightings `NO_SPEED` | Correct without GPS. Nothing is known about stopped vehicles |

No setting was changed because of this one video.

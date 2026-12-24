# BH1750, light

**Status: PARTIALLY_VERIFIED** (2026-12-24). It measures. Missing: a clear change when it is covered and lit. As the chip has no identity register, that change is the real proof.

| Check | Result |
|---|---|
| Address | `0x23` |
| Light | 15.8 to 17.5 lx, plausible for a room in the evening |
| Stability | 16.7 lx in 12 of 12 readings in 60 s, together with the BMP280 |
| Errors | 0 |
| Reaction to hand and lamp | **NOT_TESTED** |
| Accuracy | **NOT_TESTED**, no light meter |

Same command and [log](../bmp280/2026-12-24-both-sensors.txt) as the BMP280: both are read together.

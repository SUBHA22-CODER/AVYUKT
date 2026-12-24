# Phone as camera and GPS

> **Not tested with a real phone yet.** The same path was tested with a pretend phone: `python scripts/run_phone.py --rehearse`. App settings below come from the apps' documentation and source code. Names on the screen may differ.

Phone and computer must be on the same private network, for example the phone's own hotspot. **Video and positions travel unencrypted, so never use a public network.**

## 1. Camera

Install a camera app that gives an MJPEG or RTSP address, for example *IP Webcam*. In its settings choose 640×480, about 10 to 15 pictures a second, and a user name and password. Start the server and note its address.

In PowerShell on the laptop, check the stream first:

```powershell
$env:AVYUKT_CAMERA_URL = "http://<user>:<password>@<phone address>:8080/video"
cd edge; ..\.venv\Scripts\python -m avyukt_edge.check_camera --seconds 30; cd ..
```

The address stays in this window. AVYUKT hides it in its logs.

## 2. Everything together

```powershell
.venv\Scripts\python scripts/run_phone.py
```

It prints the address of the dashboard. Windows may ask whether Python may use the network: allow **private** networks only. Events from this run are marked as **real**.

## 3. Position

Without a position, fog is still judged, but stopped vehicles are never reported. This is on purpose.

*GPSLogger* (open source) can send the position. Under *Custom URL*:

| Setting | Value |
|---|---|
| URL | `http://LAPTOP-ADDRESS:8070/location` |
| Method | `POST` |
| Headers | `Authorization: Bearer TOKEN`, token from `clips/phone/phone-token.txt` |
| Body | `{"lat":%LAT,"lon":%LON,"acc":%ACC,"spd":%SPD,"dir":%DIR,"time":%TIMESTAMP}` |
| Interval | 1 second, GPS only |

- A position older than 3 seconds is not used. The receiver keeps only the newest one and never logs it.
- Android reports a heading of 0 when it has none, so exactly 0 is treated as unknown.
- If the app stops sending in the background, switch off battery saving for it.

## 4. Mounting

`--height` is the camera's height above the road in metres, `--horizon` where the horizon is in the picture (0 top, 1 bottom), `--hfov` the horizontal angle of view. Wrong values give wrong distances, and unless they come from a measured profile (`--profile config/motorcycle_profile.yaml`), every hazard stays unconfirmed. See [CAMERA_CALIBRATION.md](./CAMERA_CALIBRATION.md).

**Safe tests only:** point the camera at road footage on a screen, or stand still in a private place. Such a test shows that the parts work together. It does not measure accuracy, and distances from a screen are meaningless.

## Fog and glare limits

A large glow from lamps gives `UNKNOWN`. In the node's settings, for example `"haze": {"glare_min_area": 0.04}`:

| Name | Default | A higher value |
|---|---|---|
| `glare_min_area` | 0.02 of the picture | Fewer foggy pictures lost, more lamps taken for fog |
| `glare_soft_share` | 0.33 of the outline | The same |
| `glare_brightness` | 6 grey levels above the sky | The same |
| `glare_check` | `true` | `false` switches the check off, for comparison only |

The defaults were chosen on drawn pictures. Change them only with recorded road footage.

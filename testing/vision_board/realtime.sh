#!/bin/bash
# After any other run has ended: single JPEG pictures at 5 and 4 a second, in real time,
# as a phone's MJPEG stream would bring them. "late" says how far the program falls behind.
cd "$HOME/avyukt-vision" || exit 1
while pgrep -f "run_vision.py ride" > /dev/null; do sleep 2; done
echo "ten minutes, 3 a second, from the original video:"; cat long.txt
for rate in 5 4; do
  venv/bin/python - $rate <<'P'
import cv2, sys
rate = int(sys.argv[1]); source = cv2.VideoCapture("ride.mp4"); out = None; n = k = 0
while True:
    ok, image = source.read()
    if not ok: break
    if n / 30 >= k / rate:
        out = out or cv2.VideoWriter(f"ride{rate}.avi", cv2.VideoWriter_fourcc(*"MJPG"), rate, image.shape[1::-1])
        out.write(image); k += 1
    n += 1
out.release()
P
  echo "JPEG pictures, $rate a second:"
  venv/bin/python run_vision.py ride$rate.avi "$HOME/avyukt-test/yolox_nano.onnx" --runtime opencv --fps $rate --paced --once --seconds 90
done

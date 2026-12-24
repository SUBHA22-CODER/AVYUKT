#!/bin/bash
# Compare the variants on the UNO Q, one after another. Expects run_vision.py,
# resource_usage.py, avyukt_edge, ride.mp4 and the model in ~/avyukt-vision.
cd "$HOME/avyukt-vision" || exit 1
model="$HOME/avyukt-test/yolox_nano.onnx"
date -Is; uptime
for variant in "opencv" "onnxruntime --threads 2" "onnxruntime --threads 4"; do
  venv/bin/python run_vision.py ride.mp4 "$model" --runtime $variant --seconds 25
done
date -Is

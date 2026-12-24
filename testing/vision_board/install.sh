#!/bin/bash
# Install the camera packages on the UNO Q, only inside ~/avyukt-vision/venv.
# Needs the ARM64 files in ~/avyukt-vision/wheels. Uses no network, no sudo and no apt.
cd "$HOME/avyukt-vision" || exit 1
ls -d venv/lib/python*/site-packages/numpy 2>/dev/null && { echo "STOP: already installed"; exit 1; }
before=$(dpkg -l | sha256sum)
(cd wheels && sha256sum -c ../wheels.sha256) || { echo "STOP: a file is damaged"; exit 1; }
[ -e venv ] || python3 -m venv --without-pip venv
pip="$(ls wheels/pip-*.whl)/pip"
# The system has no pip. It runs from its own file and works only on this environment.
venv/bin/python "$pip" install --no-index --find-links wheels \
  numpy==2.4.6 opencv-python-headless==5.1.0.95 onnxruntime==1.32.0 || exit 1
venv/bin/python "$pip" freeze | tee installed.txt
venv/bin/python "$pip" check
for name in numpy cv2 onnxruntime; do
  venv/bin/python -c "import $name; print('import ok:', '$name', $name.__version__)"
done
venv/bin/python -c "import onnxruntime as o; print(o.get_available_providers())"
du -sh venv; df -h "$HOME" | tail -1
[ "$before" = "$(dpkg -l | sha256sum)" ] && echo "system packages unchanged"
python3 -c "import cv2" 2>&1 | tail -1

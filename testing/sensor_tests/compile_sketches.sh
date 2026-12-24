#!/bin/bash
# Compile the scanner and the sensor sketch on the UNO Q. Flashes nothing.
# Expects both app folders in ~/avyukt-test/build/scan.
cd "$HOME/avyukt-test/build/scan" || exit 1
for app in avyukt-i2c-scanner avyukt-sensors; do
  echo "== $app"
  ls "$app" "$app/sketch"
  [ -e "$app/sketch/sketch.yaml" ] || cp "$HOME/ArduinoApps/avyukt-led-test/sketch/sketch.yaml" "$app/sketch/"
  timeout 250 arduino-cli compile -b arduino:zephyr:unoq --output-dir "$PWD/out-$app" "$app/sketch" 2>&1 | tail -8
  echo "compile exit ${PIPESTATUS[0]}"
done
echo "== commands of the app tool"
arduino-app-cli --help | head -40
arduino-app-cli monitor --help 2>&1 | head -12

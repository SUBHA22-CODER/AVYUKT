"""Runs in the Arduino app on the UNO Q: microcontroller in, data/sensors.json out."""
import logging
import time
from datetime import datetime, timezone
from pathlib import Path

from arduino.app_utils import App, Bridge

from avyukt_edge.mcu_sensors import SensorLink

INTERVAL_S = 5
data = Path(__file__).resolve().parent.parent / "data"
data.mkdir(exist_ok=True)
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
link = SensorLink(lambda: Bridge.call("avyukt_sensors", timeout=3), data / "sensors.json")


def loop():
    link.poll(datetime.now(timezone.utc))
    time.sleep(INTERVAL_S)


App.run(user_loop=loop)

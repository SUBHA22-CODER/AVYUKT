// AVYUKT temporary test: one I2C scan of the UNO header bus (D20/D21).
#include <Arduino_RouterBridge.h>
#include <Wire.h>

void setup() {
  Monitor.begin(115200);
  delay(20000);  // time to open the Serial Monitor tab

  Monitor.println("AVYUKT I2C scan starting (Wire, D20/D21, addresses 1-126)");
  Wire.begin();

  int count = 0;
  for (int address = 1; address <= 126; address++) {
    Wire.beginTransmission(address);
    if (Wire.endTransmission() == 0) {
      Monitor.print("Found device at 0x");
      if (address < 16) Monitor.print("0");
      Monitor.println(address, HEX);
      count++;
    }
  }

  Monitor.print("Scan finished. Devices found: ");
  Monitor.println(count);
}

void loop() {}

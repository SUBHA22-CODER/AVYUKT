// AVYUKT: reads a BMP280 and a BH1750 on the UNO header bus (Wire, D20 SDA, D21 SCL).
// It sends raw register bytes. Linux checks them and does the maths, see
// edge/avyukt_edge/mcu_sensors.py and docs/MCU_INTEGRATION.md for the message.
//
// Every call starts from nothing, so a sensor that was unplugged or lost power
// works again on a later call without a restart.
#include <Arduino_RouterBridge.h>
#include <Wire.h>

const uint8_t BMP280_ID = 0x58;
const uint8_t BMP280_CONFIG = 0x80;   // 500 ms between measurements, no filter
const uint8_t BMP280_CONTROL = 0x2F;  // temperature x1, pressure x4, running

bool writeBytes(uint8_t address, const uint8_t* bytes, size_t count) {
  Wire.beginTransmission(address);
  for (size_t i = 0; i < count; i++) Wire.write(bytes[i]);
  return Wire.endTransmission() == 0;
}

bool readBytes(uint8_t address, uint8_t* bytes, size_t count) {
  if (Wire.requestFrom(address, count) != count) return false;
  for (size_t i = 0; i < count; i++) bytes[i] = Wire.read();
  return true;
}

bool readRegisters(uint8_t address, uint8_t first, uint8_t* bytes, size_t count) {
  return writeBytes(address, &first, 1) && readBytes(address, bytes, count);
}

String hex(const uint8_t* bytes, size_t count) {
  String text;
  char pair[3];
  for (size_t i = 0; i < count; i++) {
    snprintf(pair, sizeof pair, "%02x", bytes[i]);
    text += pair;
  }
  return text;
}

String readBmp280() {
  for (uint8_t address = 0x76; address <= 0x77; address++) {
    uint8_t id;
    if (!readRegisters(address, 0xD0, &id, 1)) continue;
    String start = hex(&address, 1) + ":" + hex(&id, 1) + ":";
    if (id != BMP280_ID) return start + "other";  // never write to an unknown chip
    uint8_t control;
    if (!readRegisters(address, 0xF4, &control, 1)) continue;
    if (control != BMP280_CONTROL) {  // new, or it lost power
      const uint8_t config[] = {0xF5, BMP280_CONFIG}, run[] = {0xF4, BMP280_CONTROL};
      writeBytes(address, config, 2);
      writeBytes(address, run, 2);
      return start + "wait";
    }
    uint8_t calibration[24], data[6];
    if (!readRegisters(address, 0x88, calibration, 24)) continue;
    if (!readRegisters(address, 0xF7, data, 6)) continue;
    return start + hex(calibration, 24) + ":" + hex(data, 6);
  }
  return "-";
}

String readBh1750() {
  const uint8_t addresses[] = {0x23, 0x5C}, on = 0x01, measureOnce = 0x20;
  for (uint8_t address : addresses) {
    if (!writeBytes(address, &on, 1) || !writeBytes(address, &measureOnce, 1)) continue;
    delay(200);  // the datasheet allows a measurement up to 180 ms
    uint8_t data[2];
    if (readBytes(address, data, 2)) return hex(&address, 1) + ":" + hex(data, 2);
  }
  return "-";
}

String avyuktSensors() {
  char start[20];
  snprintf(start, sizeof start, "1;%lu;", (unsigned long)millis());
  return String(start) + readBmp280() + ";" + readBh1750();
}

void setup() {
  Wire.begin();
  Bridge.begin();
  // provide_safe runs the function between calls of loop(), where Wire may be used.
  Bridge.provide_safe("avyukt_sensors", avyuktSensors);
}

void loop() {}

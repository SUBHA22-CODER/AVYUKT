// Pretend Bridge and Monitor, and the program that drives a sketch, for tests only.
#pragma once
#include "Wire.h"

struct FakeBridge {
  String (*function)() = nullptr;
  bool begin() { return true; }
  bool provide_safe(const char*, String (*f)()) { function = f; return true; }
};
inline FakeBridge Bridge;

struct FakeMonitor {
  void begin(long) {}
  void print(const char* text) { printf("%s", text); }
  void println(const char* text) { printf("%s\n", text); }
  void println(int value, int base = 10) { printf(base == HEX ? "%X\n" : "%d\n", value); }
};
inline FakeMonitor Monitor;

void setup();
void loop();
int main(int count, char** values) {
  const int16_t calibration[] = {27504, 26435, -1000, int16_t(36477), -10685, 3024,
                                 2855, 140, -7, 15500, -14600, 6000};
  memcpy(Wire.registers + 0x88, calibration, 24);
  Wire.registers[0xD0] = 0x58;
  Wire.registers[0xF7] = Wire.registers[0xFA] = 0x80;
  for (int i = 1; i < count; i++) {
    int value;
    if (sscanf(values[i], "bmp=%x", &value) == 1) Wire.bmp = value;
    if (sscanf(values[i], "light=%x", &value) == 1) Wire.light = value;
    if (sscanf(values[i], "id=%x", &value) == 1) Wire.registers[0xD0] = value;
  }
  setup();
  for (int i = 0; i < 2; i++) {
    loop();
    if (Bridge.function) printf("%s\n", Bridge.function().c_str());
  }
}

// A pretend I2C bus with an optional BMP280 and BH1750, for tests only.
#pragma once
#include "Arduino.h"

struct FakeWire {
  int bmp = 0, light = 0;
  uint8_t registers[256] = {};
  uint8_t target = 0, pointer = 0;
  unsigned long light_ready = 0;
  std::vector<uint8_t> sent, received;
  size_t position = 0;

  void begin() {}
  void beginTransmission(int address) { target = address; sent.clear(); }
  void write(int value) { sent.push_back(value); }
  uint8_t endTransmission() {
    if (!target || (target != bmp && target != light)) return 1;
    if (target == light) {
      if (sent.size() && sent[0] == 0x20) light_ready = fake_time + 180;
    } else if (sent.size()) {
      pointer = sent[0];
      for (size_t i = 1; i < sent.size(); i++) registers[uint8_t(pointer + i - 1)] = sent[i];
      if (sent.size() > 1 && pointer == 0xF4) {  // awake: the datasheet's example values
        const uint8_t data[] = {0x65, 0x5A, 0xC0, 0x7E, 0xED, 0x00};
        memcpy(registers + 0xF7, data, 6);
      }
    }
    return 0;
  }
  size_t requestFrom(int address, size_t count) {
    received.clear();
    position = 0;
    if (!address || (address != bmp && address != light)) return 0;
    for (size_t i = 0; i < count; i++) {
      if (address == bmp) received.push_back(registers[uint8_t(pointer + i)]);
      else received.push_back(fake_time < light_ready ? 0 : (i ? 0x90 : 0x01));
    }
    return count;
  }
  int available() { return received.size() - position; }
  int read() { return available() ? received[position++] : -1; }
};
inline FakeWire Wire;

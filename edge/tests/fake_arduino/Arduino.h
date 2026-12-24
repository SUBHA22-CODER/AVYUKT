// Just enough of Arduino to run the sketches on a computer, for tests only.
#pragma once
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <map>
#include <string>
#include <vector>
#define HEX 16
typedef std::string String;
inline unsigned long fake_time = 1000;
inline unsigned long millis() { return fake_time; }
inline void delay(unsigned long ms) { fake_time += ms; }

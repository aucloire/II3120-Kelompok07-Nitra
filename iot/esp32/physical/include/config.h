#pragma once
#include <stdint.h>

namespace config {
constexpr int tempPin = 4;
constexpr int sdaPin = 21;
constexpr int sclPin = 22;
constexpr uint8_t adcAddress = 0x48;
constexpr uint8_t doChannel = 0;
constexpr uint8_t phChannel = 1;
constexpr uint32_t sampleIntervalMs = 300000;
constexpr uint32_t previewIntervalMs = 5000;
constexpr uint32_t wifiRetryMs = 15000;
constexpr uint32_t clockMaxAgeMs = 6UL * 60 * 60 * 1000;
constexpr double calibrationTempToleranceC = 1.0;
constexpr double maxVoltageSpreadMv = 50.0;
}

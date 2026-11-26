#pragma once
#include "measurement.h"

namespace calibration {
constexpr bool temperatureVerified = false;
constexpr double temperatureOffsetC = 0.0;
constexpr nitra::Calibration oxygen{false, {0, 0, 0}, {0, 0, 0}};
constexpr nitra::Calibration ph{false, {0, 0, 0}, {0, 0, 0}};
}

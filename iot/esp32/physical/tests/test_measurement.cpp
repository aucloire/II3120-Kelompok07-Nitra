#include <cassert>
#include <cmath>
#include <limits>
#include "measurement.h"

int main() {
    using namespace nitra;
    const auto nan = std::numeric_limits<double>::quiet_NaN();
    const auto temp = temperature(25, true, 0.2);
    const Calibration oxygen{true, {100, 1, 25}, {900, 8, 25}};
    const Calibration ph{true, {1700, 4, 25}, {1300, 10, 25}};
    assert(temp.available && std::abs(temp.value - 25.2) < 0.001);
    assert(!temperature(-127, true, 0).available);
    assert(!temperature(85, true, 0).available);
    assert(!temperature(25, false, 0).available);
    assert(!temperature(nan, true, 0).available);
    assert(!temperature(25, true, 4).available);
    assert(calibrationValid(oxygen, Parameter::DO, 1));
    assert(calibrationValid(ph, Parameter::PH, 1));
    auto doValue = convert(500, temp, oxygen, Parameter::DO, 1);
    auto phValue = convert(1500, temp, ph, Parameter::PH, 1);
    assert(doValue.available && std::abs(doValue.value - 4.5) < 0.001);
    assert(phValue.available && std::abs(phValue.value - 7) < 0.001);
    assert(!convert(99, temp, oxygen, Parameter::DO, 1).available);
    assert(!convert(901, temp, oxygen, Parameter::DO, 1).available);
    assert(!convert(nan, temp, oxygen, Parameter::DO, 1).available);
    assert(!convert(500, {true, 27}, oxygen, Parameter::DO, 1).available);
    assert(!convert(500, missing(), oxygen, Parameter::DO, 1).available);
    assert(!convert(500, temp, {false, oxygen.a, oxygen.b}, Parameter::DO, 1).available);
    assert(!calibrationValid({true, {100, 1, 25}, {101, 8, 25}}, Parameter::DO, 1));
    assert(!calibrationValid({true, {100, 8, 25}, {900, 1, 25}}, Parameter::DO, 1));
    assert(!calibrationValid({true, {100, 1, 25}, {900, 8, 28}}, Parameter::DO, 1));
    assert(!calibrationValid(oxygen, Parameter::PH, 1));
    const std::string utc = "2026-11-26T00:00:00Z";
    const std::string body = payload("SEN-001", utc, doValue, phValue, temp);
    assert(body == "{\"deviceId\":\"SEN-001\",\"sourceType\":\"iot\",\"recordedAt\":\"2026-11-26T00:00:00Z\",\"measurements\":[{\"parameterCode\":\"DO\",\"value\":4.50,\"unit\":\"mg/L\"},{\"parameterCode\":\"PH\",\"value\":7.00,\"unit\":null},{\"parameterCode\":\"TEMPERATURE\",\"value\":25.20,\"unit\":\"\xC2\xB0" "C\"}]}");
    assert(payload("SEN-001", utc, missing(), missing(), temp).find("\"parameterCode\":\"TEMPERATURE\"") != std::string::npos);
    assert(payload("SEN-001", utc, missing(), missing(), temp).find("\"parameterCode\":\"DO\"") == std::string::npos);
    assert(payload("SEN-001", utc, {true, nan}, {true, 15}, missing()).empty());
    assert(payload("SEN-001", utc, missing(), missing(), missing()).empty());
    assert(payload("SEN-001", "", doValue, phValue, temp).empty());
    assert(payload("SEN-001", "2026-11-26T00:00:00", doValue, phValue, temp).empty());
    assert(payload("bad\"id", utc, doValue, phValue, temp).empty());
    assert(body.find("SALINITY") == std::string::npos);
    assert(body.find("sourceIdentifier") == std::string::npos);
}

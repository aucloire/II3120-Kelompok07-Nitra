#include <cassert>
#include <cmath>
#include <limits>
#include "measurement.h"

int main() {
    using namespace nitra;
    const auto nan = std::numeric_limits<double>::quiet_NaN();
    const auto temp = temperature(25, true, 0.2);
    const Calibration ph{true, {1700, 4, 25}, {1300, 10, 25}};
    assert(temp.available && std::abs(temp.value - 25.2) < 0.001);
    assert(!temperature(-127, true, 0).available);
    assert(!temperature(85, true, 0).available);
    assert(!temperature(25, false, 0).available);
    assert(!temperature(nan, true, 0).available);
    assert(!temperature(25, true, 4).available);
    assert(calibrationValid(ph, 1));
    assert(calibrationValid({true, {1300, 4, 25}, {1700, 10, 25}}, 1));
    auto phValue = convert(1500, temp, ph, 1);
    assert(phValue.available && std::abs(phValue.value - 7) < 0.001);
    assert(!convert(1299, temp, ph, 1).available);
    assert(!convert(1701, temp, ph, 1).available);
    assert(!convert(nan, temp, ph, 1).available);
    assert(!convert(1500, {true, 27}, ph, 1).available);
    assert(!convert(1500, missing(), ph, 1).available);
    assert(!convert(1500, temp, {false, ph.a, ph.b}, 1).available);
    assert(!calibrationValid({true, {100, 4, 25}, {101, 10, 25}}, 1));
    assert(!calibrationValid({true, {100, 4, 25}, {900, 5, 25}}, 1));
    assert(!calibrationValid({true, {100, 4, 25}, {900, 10, 28}}, 1));
    const std::string utc = "2026-11-26T00:00:00Z";
    const std::string body = payload("SEN-HYBRID-001", utc, phValue, temp);
    assert(body == "{\"deviceId\":\"SEN-HYBRID-001\",\"sourceType\":\"iot\",\"recordedAt\":\"2026-11-26T00:00:00Z\",\"measurements\":[{\"parameterCode\":\"PH\",\"value\":7.00,\"unit\":null},{\"parameterCode\":\"TEMPERATURE\",\"value\":25.20,\"unit\":\"\xC2\xB0" "C\"}]}");
    assert(payload("SEN-HYBRID-001", utc, missing(), temp).find("\"parameterCode\":\"PH\"") == std::string::npos);
    assert(payload("SEN-HYBRID-001", utc, {true, 15}, missing()).empty());
    assert(payload("SEN-HYBRID-001", utc, missing(), missing()).empty());
    assert(payload("SEN-HYBRID-001", "", phValue, temp).empty());
    assert(payload("SEN-HYBRID-001", "2026-11-26T00:00:00", phValue, temp).empty());
    assert(payload("bad\"id", utc, phValue, temp).empty());
    assert(body.find("\"DO\"") == std::string::npos);
    assert(body.find("SALINITY") == std::string::npos);
    assert(body.find("TDS") == std::string::npos);
    assert(body.find("sourceIdentifier") == std::string::npos);
}

#pragma once
#include <cmath>
#include <cstdio>
#include <string>

namespace nitra {
struct Value {
    bool available;
    double value;
};
struct Reference {
    double mv;
    double value;
    double tempC;
};
struct Calibration {
    bool enabled;
    Reference a;
    Reference b;
};
enum class Parameter { DO, PH };

inline bool inRange(double value, double low, double high) {
    return std::isfinite(value) && value >= low && value <= high;
}

inline Value missing() { return {false, 0.0}; }

inline Value temperature(double raw, bool verified, double offset) {
    if (!verified || !inRange(raw, -5, 60) || !inRange(offset, -3, 3)) return missing();
    double corrected = raw + offset;
    return inRange(corrected, -5, 60) ? Value{true, corrected} : missing();
}

inline bool calibrationValid(const Calibration& c, Parameter p, double tolerance) {
    const double maximum = p == Parameter::PH ? 14.0 : 40.0;
    const double minDelta = p == Parameter::PH ? 2.0 : 1.0;
    if (!c.enabled || !inRange(tolerance, 0, 2) ||
        !inRange(c.a.mv, 0, 3000) || !inRange(c.b.mv, 0, 3000) ||
        !inRange(c.a.value, 0, maximum) || !inRange(c.b.value, 0, maximum) ||
        !inRange(c.a.tempC, 0, 40) || !inRange(c.b.tempC, 0, 40) ||
        std::abs(c.b.mv - c.a.mv) < 50 || std::abs(c.b.value - c.a.value) < minDelta ||
        std::abs(c.b.tempC - c.a.tempC) > tolerance) return false;
    const double slope = (c.b.value - c.a.value) / (c.b.mv - c.a.mv);
    return p == Parameter::PH ? slope < 0 : slope > 0;
}

inline Value convert(double mv, Value temp, const Calibration& c, Parameter p, double tolerance) {
    if (!temp.available || !calibrationValid(c, p, tolerance) ||
        !inRange(mv, 0, 3000) || !inRange(temp.value, 0, 40) ||
        std::abs(temp.value - c.a.tempC) > tolerance ||
        std::abs(temp.value - c.b.tempC) > tolerance) return missing();
    const double ratio = (mv - c.a.mv) / (c.b.mv - c.a.mv);
    if (!inRange(ratio, 0, 1)) return missing();
    const double value = c.a.value + ratio * (c.b.value - c.a.value);
    return inRange(value, 0, p == Parameter::PH ? 14 : 40) ? Value{true, value} : missing();
}

inline bool validIdentity(const std::string& id) {
    if (id.empty() || id.size() > 32) return false;
    for (char c : id) {
        if (!((c >= 'a' && c <= 'z') || (c >= 'A' && c <= 'Z') ||
              (c >= '0' && c <= '9') || c == '-' || c == '_')) return false;
    }
    return true;
}

inline bool utcFormat(const std::string& s) {
    if (s.size() != 20) return false;
    for (size_t i = 0; i < s.size(); ++i) {
        char expected = '\0';
        switch (i) {
            case 4: case 7: expected = '-'; break;
            case 10: expected = 'T'; break;
            case 13: case 16: expected = ':'; break;
            case 19: expected = 'Z'; break;
        }
        if (expected ? s[i] != expected : (s[i] < '0' || s[i] > '9')) return false;
    }
    return true;
}

inline void append(std::string& rows, const char* code, Value v, const char* unit,
                   double low, double high) {
    if (!v.available || !inRange(v.value, low, high)) return;
    char number[32];
    std::snprintf(number, sizeof(number), "%.2f", v.value == 0 ? 0.0 : v.value);
    if (!rows.empty()) rows += ',';
    rows += std::string("{\"parameterCode\":\"") + code + "\",\"value\":" + number + ",\"unit\":" + unit + "}";
}

inline std::string payload(const std::string& device, const std::string& utc,
                           Value oxygen, Value ph, Value temp) {
    if (!validIdentity(device) || !utcFormat(utc)) return {};
    std::string rows;
    append(rows, "DO", oxygen, "\"mg/L\"", 0, 40);
    append(rows, "PH", ph, "null", 0, 14);
    append(rows, "TEMPERATURE", temp, "\"\xC2\xB0" "C\"", -5, 60);
    if (rows.empty()) return {};
    return "{\"deviceId\":\"" + device + "\",\"sourceType\":\"iot\",\"recordedAt\":\"" + utc +
           "\",\"measurements\":[" + rows + "]}";
}
}

#include <Arduino.h>
#include <ArduinoJson.h>
#include <Adafruit_ADS1X15.h>
#include <DallasTemperature.h>
#include <HTTPClient.h>
#include <OneWire.h>
#include <WiFi.h>
#include <Wire.h>
#include <algorithm>
#include <atomic>
#include <cstring>
#include <ctime>
#include <esp_sntp.h>
#include "config.h"
#include "measurement.h"
#if __has_include("secrets.h")
#include "secrets.h"
#else
#include "secrets.example.h"
#endif
#if __has_include("calibration.h")
#include "calibration.h"
#else
#include "calibration.example.h"
#endif

namespace {
OneWire oneWire(config::tempPin);
DallasTemperature waterTemperature(&oneWire);
Adafruit_ADS1115 adc;
std::atomic<bool> clockSynced{false};
std::atomic<uint32_t> lastClockSync{0};
uint32_t lastWifiAttempt = 0;
uint32_t lastPreview = 0;
uint32_t lastPublish = 0;
bool adcReady = false;
bool firstPublish = true;

void onTimeSync(struct timeval*) {
    lastClockSync.store(millis());
    clockSynced.store(true);
}

bool clockReady() {
    return clockSynced.load() && millis() - lastClockSync.load() <= config::clockMaxAgeMs;
}

std::string timestamp() {
    if (!clockReady()) return {};
    time_t now = time(nullptr);
    if (now < 1704067200) return {};
    struct tm utc{};
    if (!gmtime_r(&now, &utc)) return {};
    char buffer[21];
    if (!strftime(buffer, sizeof(buffer), "%Y-%m-%dT%H:%M:%SZ", &utc)) return {};
    return buffer;
}

bool i2cPresent() {
    Wire.beginTransmission(config::adcAddress);
    return Wire.endTransmission() == 0;
}

nitra::Value readVoltage(uint8_t channel) {
    if (!adcReady || !i2cPresent() || channel > 1) return nitra::missing();
    double samples[7];
    const uint16_t mux = channel == 0 ? ADS1X15_REG_CONFIG_MUX_SINGLE_0 : ADS1X15_REG_CONFIG_MUX_SINGLE_1;
    for (double& sample : samples) {
        adc.startADCReading(mux, false);
        uint32_t started = millis();
        while (!adc.conversionComplete()) {
            if (millis() - started > 100) return nitra::missing();
            delay(1);
        }
        if (!i2cPresent()) return nitra::missing();
        sample = adc.computeVolts(adc.getLastConversionResults()) * 1000.0;
        if (!nitra::inRange(sample, 0, 3000)) return nitra::missing();
    }
    std::sort(samples, samples + 7);
    if (samples[6] - samples[0] > config::maxVoltageSpreadMv) return nitra::missing();
    return {true, samples[3]};
}

void printValue(const char* label, nitra::Value reading) {
    Serial.print(label);
    if (reading.available) Serial.print(reading.value, 2);
    else Serial.print("unavailable");
    Serial.print(' ');
}

void send(const std::string& body) {
    if (body.empty()) { Serial.println("Ingestion skipped: no eligible measurement or synchronized timestamp"); return; }
    if (WiFi.status() != WL_CONNECTED) { Serial.println("Ingestion skipped: Wi-Fi unavailable"); return; }
    WiFiClient client;
    HTTPClient http;
    String url = String(local::backendUrl) + "/api/v1/ponds/" + local::pondId + "/readings";
    http.setConnectTimeout(3000);
    http.setTimeout(5000);
    http.setFollowRedirects(HTTPC_DISABLE_FOLLOW_REDIRECTS);
    if (!http.begin(client, url)) { Serial.println("Ingestion unavailable: HTTP setup"); return; }
    http.addHeader("Content-Type", "application/json");
    http.addHeader("X-Device-Key", local::deviceKey);
    int code = http.POST(String(body.c_str()));
    Serial.printf("Ingestion HTTP %d\n", code);
    if (code == 201) {
        StaticJsonDocument<768> result;
        if (!deserializeJson(result, http.getString())) {
            const char* validation = result["validationStatus"] | "unknown";
            const char* readingId = result["readingId"] | "";
            if (std::strcmp(validation, "valid") == 0 && *readingId) {
                Serial.printf("Reading %s: valid (server screening only)\n", readingId);
            } else if (std::strcmp(validation, "invalid") == 0) {
                Serial.printf("Reading %s: invalid\n", readingId);
            } else Serial.println("Acceptance response incomplete; check history");
        } else Serial.println("Acceptance response unreadable; check history");
    } else if (code <= 0) Serial.println("Delivery uncertain; no automatic resend");
    http.end();
}

bool publishConfigValid() {
    return nitra::validIdentity(local::pondId) && nitra::validIdentity(local::deviceId) &&
           std::strlen(local::deviceKey) >= 16 && std::strlen(local::wifiSsid) > 0 &&
           String(local::backendUrl).startsWith("http://") && !String(local::backendUrl).endsWith("/");
}
}

void setup() {
    Serial.begin(115200);
    Wire.begin(config::sdaPin, config::sclPin);
    Wire.setTimeOut(50);
    adcReady = adc.begin(config::adcAddress, &Wire);
    adc.setGain(GAIN_ONE);
    waterTemperature.begin();
    waterTemperature.setResolution(12);
    if (local::publishEnabled && publishConfigValid()) {
        WiFi.mode(WIFI_STA);
        WiFi.begin(local::wifiSsid, local::wifiPassword);
        lastWifiAttempt = millis();
        sntp_set_time_sync_notification_cb(onTimeSync);
        configTime(0, 0, local::ntpServer);
        Serial.println("Physical node: publication enabled for verified measurements");
    } else Serial.println("Physical node: local preview only");
    lastPreview = millis() - config::previewIntervalMs;
}

void loop() {
    const bool publishing = local::publishEnabled && publishConfigValid();
    uint32_t now = millis();
    if (publishing && WiFi.status() != WL_CONNECTED && now - lastWifiAttempt >= config::wifiRetryMs) {
        lastWifiAttempt = now;
        WiFi.reconnect();
    }
    if (now - lastPreview < config::previewIntervalMs) { delay(20); return; }
    lastPreview = now;
    if (!adcReady || !i2cPresent()) {
        adcReady = adc.begin(config::adcAddress, &Wire);
        adc.setGain(GAIN_ONE);
    }
    waterTemperature.begin();
    if (waterTemperature.getDeviceCount() == 1) waterTemperature.setResolution(12);
    waterTemperature.requestTemperatures();
    double raw = waterTemperature.getTempCByIndex(0);
    auto temp = nitra::temperature(raw, calibration::temperatureVerified && waterTemperature.getDeviceCount() == 1,
                                   calibration::temperatureOffsetC);
    auto doMv = readVoltage(config::doChannel);
    auto phMv = readVoltage(config::phChannel);
    auto oxygen = doMv.available ? nitra::convert(doMv.value, temp, calibration::oxygen,
                             nitra::Parameter::DO, config::calibrationTempToleranceC) : nitra::missing();
    auto ph = phMv.available ? nitra::convert(phMv.value, temp, calibration::ph,
                             nitra::Parameter::PH, config::calibrationTempToleranceC) : nitra::missing();
    std::string recordedAt = timestamp();
    printValue("rawTempC=", {nitra::inRange(raw, -5, 60), raw});
    printValue("DO_mV=", doMv);
    printValue("pH_mV=", phMv);
    printValue("temperature_C=", temp);
    printValue("DO_mg/L=", oxygen);
    printValue("pH=", ph);
    Serial.printf("clock=%s wifi=%s\n", clockReady() ? "synced" : "unavailable",
                  WiFi.status() == WL_CONNECTED ? "connected" : "unavailable");
    if (!publishing || WiFi.status() != WL_CONNECTED || recordedAt.empty()) return;
    if (firstPublish || now - lastPublish >= config::sampleIntervalMs) {
        firstPublish = false;
        lastPublish = now;
        send(nitra::payload(local::deviceId, recordedAt, oxygen, ph, temp));
    }
}

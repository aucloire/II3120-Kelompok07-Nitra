/*
 * Nitra virtual device in Wokwi (ESP32 demonstration only).
 * DO/pH/salinity are potentiometer positions, NOT physical water sensors.
 * DS18B20 is itself emulated by Wokwi. No Wi-Fi, HTTP, physical sensing,
 * aerator command, timestamp claim, or operational AI in this firmware.
 */
#include <Arduino.h>
#include <cmath>
#include <Wire.h>
#include <OneWire.h>
#include <DallasTemperature.h>
#include <Adafruit_GFX.h>
#include <Adafruit_SSD1306.h>

constexpr int PIN_DO = 34;
constexpr int PIN_PH = 35;
constexpr int PIN_SALINITY = 32;
constexpr int PIN_TEMP = 4;
constexpr int PIN_DEMO_LED = 2;
constexpr int PIN_SDA = 21;
constexpr int PIN_SCL = 22;
constexpr float DEMO_DO_INDICATOR = 3.5f;  // demo only, NOT an aquaculture safety threshold

OneWire oneWire(PIN_TEMP);
DallasTemperature temperatureSensor(&oneWire);
Adafruit_SSD1306 oled(128, 64, &Wire, -1);
bool hasDisplay = false;

float dial(int pin, float low, float high) {
  // These are illustrative display scales, not real electrode calibration curves.
  float position = constrain(analogRead(pin) / 4095.0f, 0.0f, 1.0f);
  return low + (high - low) * position;
}

void setup() {
  Serial.begin(115200);
  pinMode(PIN_DEMO_LED, OUTPUT);
  digitalWrite(PIN_DEMO_LED, LOW);
  analogReadResolution(12);
  Wire.begin(PIN_SDA, PIN_SCL);
  temperatureSensor.begin();
  hasDisplay = oled.begin(SSD1306_SWITCHCAPVCC, 0x3C);
  if (hasDisplay) {
    oled.clearDisplay();
    oled.setTextSize(1);
    oled.setTextColor(SSD1306_WHITE);
    oled.setCursor(0, 0);
    oled.println("Nitra Wokwi SIM");
    oled.println("virtual device only");
    oled.display();
  }
  Serial.println("NITRA VIRTUAL DEVICE - all outputs are synthetic");
}

void loop() {
  float dissolvedOxygen = dial(PIN_DO, 1.0f, 9.0f);
  float ph = dial(PIN_PH, 6.4f, 8.8f);
  float salinity = dial(PIN_SALINITY, 5.0f, 40.0f);
  temperatureSensor.requestTemperatures();
  float tempC = temperatureSensor.getTempCByIndex(0);
  bool tempAvailable = tempC != DEVICE_DISCONNECTED_C && std::isfinite(tempC) && tempC >= -5.0f && tempC <= 60.0f;
  bool demoLowDo = dissolvedOxygen < DEMO_DO_INDICATOR;
  digitalWrite(PIN_DEMO_LED, demoLowDo ? HIGH : LOW);

  if (hasDisplay) {
    oled.clearDisplay();
    oled.setCursor(0, 0);
    oled.println("NITRA - WOKWI SIM");
    oled.print("DO: "); oled.print(dissolvedOxygen, 2); oled.println(" mg/L*");
    oled.print("pH: "); oled.println(ph, 2);
    oled.print("Temp: ");
    if (tempAvailable) oled.print(tempC, 1);
    else oled.print("N/A");
    oled.println(" C (SIM)");
    oled.print("Sal: "); oled.print(salinity, 1); oled.println(" ppt*");
    oled.println(demoLowDo ? "DEMO: DO LOW" : "DEMO: NORMAL");
    oled.display();
  }

  // Serial JSON is a preview, intentionally NOT the ingestion payload:
  // no recordedAt (Wokwi has no independently validated wall clock).
  Serial.print("{\"kind\":\"nitra_wokwi_preview_v1\",\"sourceType\":\"simulation\",\"sourceIdentifier\":\"WOKWI-001\",\"uptimeMs\":");
  Serial.print(millis());
  Serial.print(",\"measurements\":[{\"parameterCode\":\"DO\",\"value\":");
  Serial.print(dissolvedOxygen, 2);
  Serial.print(",\"unit\":\"mg/L\"},{\"parameterCode\":\"PH\",\"value\":");
  Serial.print(ph, 2);
  Serial.print(",\"unit\":null},{\"parameterCode\":\"SALINITY\",\"value\":");
  Serial.print(salinity, 2);
  Serial.print(",\"unit\":\"ppt\"}");
  if (tempAvailable) {
    Serial.print(", {\"parameterCode\":\"TEMPERATURE\",\"value\":");
    Serial.print(tempC, 2);
    Serial.print(",\"unit\":\"\xC2\xB0" "C\"}");
  }
  Serial.println("]}");
  delay(1500);
}

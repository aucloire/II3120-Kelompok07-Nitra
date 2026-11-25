/*
 * Nitra virtual device in Wokwi (ESP32 demonstration only).
 * DO/pH/salinity are slide-potentiometer signals, NOT physical water sensors.
 * DS18B20 is itself emulated by Wokwi. Optional HTTP sends *only* to a
 * loopback-only Python relay through a PRIVATE Wokwi IoT Gateway. No API key,
 * physical sensing, aerator command, device wall time, or operational AI.
 * The D-key demo ramps down synthetic DO without moving a real actuator.
 */
#include <Arduino.h>
#include <cmath>
#include <Wire.h>
#include <OneWire.h>
#include <DallasTemperature.h>
#include <Adafruit_GFX.h>
#include <Adafruit_SSD1306.h>

// Default OFF: the browser Public Gateway cannot reach your localhost.
// Change to 1 only when using a PRIVATE Wokwi IoT Gateway + local relay.
#define NITRA_RELAY_ENABLED 0
#if NITRA_RELAY_ENABLED
#include <WiFi.h>
#include <HTTPClient.h>
#endif

constexpr int PIN_DO = 34;
constexpr int PIN_PH = 35;
constexpr int PIN_SALINITY = 32;
constexpr int PIN_TEMP = 4;
constexpr int PIN_DEMO_LED = 2;
constexpr int PIN_DECLINE_BUTTON = 25;
constexpr int PIN_SDA = 21;
constexpr int PIN_SCL = 22;
constexpr float DEMO_DO_INDICATOR = 3.5f;  // demo only, NOT an aquaculture safety threshold

OneWire oneWire(PIN_TEMP);
DallasTemperature temperatureSensor(&oneWire);
Adafruit_SSD1306 oled(128, 64, &Wire, -1);
bool hasDisplay = false;
bool declineMode = false;
bool previousButtonPressed = false;
unsigned long declineStartedMs = 0;
#if NITRA_RELAY_ENABLED
constexpr unsigned long RELAY_PERIOD_MS = 7500;
unsigned long lastRelayAttemptMs = 0;
#endif

// Test-only synthetic DO, not a measured water-quality trend or forecast.
float syntheticDoDecline(unsigned long elapsedMs) {
  float elapsedSeconds = elapsedMs / 1000.0f;
  return constrain(6.60f - elapsedSeconds * 0.14f, 2.40f, 6.60f);
}

float dial(int pin, float low, float high) {
  // These are illustrative display scales, not real electrode calibration curves.
  float position = constrain(analogRead(pin) / 4095.0f, 0.0f, 1.0f);
  return low + (high - low) * position;
}

String previewFrame(float dissolvedOxygen, float ph, float salinity,
                    bool tempAvailable, float tempC, bool declining,
                    unsigned long uptime) {
  // Device uptime is only for sequence tracking. Host relay creates recordedAt.
  String output;
  output.reserve(420);
  output += "{\"kind\":\"nitra_wokwi_preview_v1\",\"sourceType\":\"simulation\",\"sourceIdentifier\":\"WOKWI-001\",\"uptimeMs\":";
  output += String(uptime);
  output += declining ? ",\"demoMode\":\"oxygen_decline\"" : ",\"demoMode\":\"manual_sliders\"";
  output += ",\"measurements\":[{\"parameterCode\":\"DO\",\"value\":";
  output += String(dissolvedOxygen, 2);
  output += ",\"unit\":\"mg/L\"},{\"parameterCode\":\"PH\",\"value\":";
  output += String(ph, 2);
  output += ",\"unit\":null},{\"parameterCode\":\"SALINITY\",\"value\":";
  output += String(salinity, 2);
  output += ",\"unit\":\"ppt\"}";
  if (tempAvailable) {
    output += ",{\"parameterCode\":\"TEMPERATURE\",\"value\":";
    output += String(tempC, 2);
    output += ",\"unit\":\"\xC2\xB0" "C\"}";
  }
  output += "]}";
  return output;
}

#if NITRA_RELAY_ENABLED
void sendToLocalRelay(const String &preview) {
  // This URL is available ONLY via Private Wokwi IoT Gateway; never put
  // NITRA_SIMULATION_API_KEY in the sketch or call the backend directly.
  if (WiFi.status() != WL_CONNECTED) return;
  HTTPClient http;
  http.setConnectTimeout(1500);
  http.setTimeout(2500);
  if (!http.begin("http://host.wokwi.internal:8765/telemetry")) {
    Serial.println("NITRA RELAY: cannot open local gateway");
    return;
  }
  http.addHeader("Content-Type", "application/json");
  int status = http.POST(preview);
  Serial.print("NITRA RELAY: HTTP status ");
  Serial.println(status);  // 200 means relay accepted the frame, not field calibration.
  http.end();
}
#endif

void setup() {
  Serial.begin(115200);
  pinMode(PIN_DEMO_LED, OUTPUT);
  pinMode(PIN_DECLINE_BUTTON, INPUT_PULLUP);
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
#if NITRA_RELAY_ENABLED
  WiFi.begin("Wokwi-GUEST", "", 6);
  Serial.println("NITRA RELAY: PRIVATE gateway required; no backend secret in firmware");
#endif
}

void loop() {
  // Wokwi button has bounce disabled. A physical button would need debounce.
  bool buttonPressed = digitalRead(PIN_DECLINE_BUTTON) == LOW;
  if (buttonPressed && !previousButtonPressed) {
    declineMode = !declineMode;
    if (declineMode) declineStartedMs = millis();
    Serial.println(declineMode ? "DEMO: synthetic oxygen decline started" : "DEMO: manual slider restored");
  }
  previousButtonPressed = buttonPressed;

  float dissolvedOxygen = declineMode
      ? syntheticDoDecline(millis() - declineStartedMs)
      : dial(PIN_DO, 1.0f, 9.0f);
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
    oled.println("NITRA VIRTUAL NODE");
    oled.print("DO: "); oled.print(dissolvedOxygen, 2); oled.println(" mg/L*");
    oled.print("pH: "); oled.println(ph, 2);
    oled.print("Temp: ");
    if (tempAvailable) oled.print(tempC, 1);
    else oled.print("N/A");
    oled.println(" C (SIM)");
    oled.print("Sal*: "); oled.print(salinity, 1); oled.println(" ppt");
    oled.println(declineMode ? "MODE: DO DECLINE" : "MODE: SLIDERS");
    oled.println(demoLowDo ? "FLAG: LOW DO [SIM]" : "FLAG: NORMAL [SIM]");
    oled.display();
  }

  // Preview stays sourceType=simulation. The host relay stamps the UTC time.
  String preview = previewFrame(dissolvedOxygen, ph, salinity,
                                tempAvailable, tempC, declineMode, millis());
  Serial.println(preview);
#if NITRA_RELAY_ENABLED
  if (millis() - lastRelayAttemptMs >= RELAY_PERIOD_MS) {
    lastRelayAttemptMs = millis();
    sendToLocalRelay(preview);
  }
#endif
  delay(1500);
}

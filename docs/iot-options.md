# Opsi Integrasi IoT Nitrá

- Python local HTTP simulator: fastest backend contract testing; does **not** prove ESP32 firmware or hardware.
- Wokwi ESP32 simulator: can execute ESP32 firmware, emulate pins/sensors, send HTTP requests. Virtual reading `sourceType=simulation`, not actual.
- Physical ESP32: provides real communications and sensor integration evidence (only measured parameters may be labeled IoT physical); requires calibration, stable Wi-Fi, electrical and physical safety.
- Hybrid recommendation: build backend against a clearly labeled local simulator now, then firmware-compatible ESP32/Wokwi, physical DS18B20/pH if feasible.

If using Wokwi hosted **public gateway**, it cannot access a backend bound to localhost. Wokwi private gateway has local network access, with availability restrictions, or a controlled publicly reachable staging endpoint with HTTPS is required. Do not expose unsecured device command routes to the internet.

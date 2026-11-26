# Nitrá IoT environments

Choose the environment that matches the verification objective. Do not combine sources in an active forecasting history.

| Environment | Purpose | Boundary |
|---|---|---|
| [Integrated software demonstration](../ai/demo/README.md) | `P001`, with synthetic DO, pH and temperature from `SIM-DEMO-001`, trained demonstration models and the software aerator controller | No physical sensor or actuator claim |
| [Physical ESP32](../iot/esp32/physical/README.md) | `P-HYBRID`, with pH and temperature through `SEN-HYBRID-001` on a private development network | Reference firmware and circuit provided. Assembly, calibration and hardware acceptance remain required |
| [DO dataset replay](../iot/simulator/DO_REPLAY.md) | Synthetic DO from `SIM-DO-001` in `P-HYBRID` | Accelerated replay is not compatible five-minute model history. No physical DO sensing |
| [HTTP telemetry simulator](../iot/simulator/README.md) | API regression with synthetic inputs | Use an isolated development database, not the active AI demonstration history |
| [Wokwi](../iot/esp32/wokwi/README.md) | Virtual signals, optional local relay | No physical calibration or actuation |

The integrated software demonstration is the entry point before physical assembly. The hybrid configuration is reserved for hardware integration. Salinity remains unavailable in both. The Wokwi public gateway cannot access localhost. Never expose the development API or raw device credentials to the internet.

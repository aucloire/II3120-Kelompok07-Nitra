# Nitrá IoT environments

Choose the environment that matches the verification objective. Do not combine sources in an active forecasting history.

| Environment | Purpose | Boundary |
|---|---|---|
| [Integrated software demonstration](../ai/demo/README.md) | `P001`, with synthetic DO, pH and temperature from `SIM-DEMO-001`, trained demonstration models and the software aerator controller | No physical sensor or actuator claim |
| [Physical ESP32](../iot/esp32/physical/README.md) | `P-HYBRID`, with pH and temperature through `SEN-HYBRID-001` on a private development network | Reference circuit and firmware for supervised integration. Physical acceptance follows its own protocol |
| [DO dataset replay](../iot/simulator/DO_REPLAY.md) | Synthetic DO from `SIM-DO-001` in local `P-HYBRID` | Accelerated replay is not compatible five-minute model history. No physical DO sensing |
| [Hosted hybrid publisher](../ai/demo/README.md#hosted-prototype) | Independent synthetic DO from `SIM-DO-001` in the optional hosted `P-HYBRID` | Request-driven periodic signal. No external replay, AI forecast or aerator control |
| [HTTP telemetry simulator](../iot/simulator/README.md) | API regression with synthetic inputs | Use an isolated development database, not the active AI demonstration history |
| [Wokwi](../iot/esp32/wokwi/README.md) | Virtual signals, optional local relay | No physical calibration or actuation |

The software and hybrid environments support distinct verification objectives. P001 provides repeatable AI inputs, while P-HYBRID isolates sensor integration and provenance. Salinity is outside the measurement scope in both. The Wokwi public gateway cannot access localhost. Keep private development endpoints and device credentials within their intended network boundary.

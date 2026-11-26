# Nitrá | IoT environments

- Physical ESP32: pH and temperature acquisition through actual probes, a registered device identity and the existing ingestion API. See the [physical device guide](../iot/esp32/physical/README.md) for the reference circuit and calibration conditions. Physical verification remains required.
- [DO dataset replay](../iot/simulator/DO_REPLAY.md): fixed synthetic DO observations for the dedicated development pond; no physical sensing or operational forecasts.
- Python HTTP simulator: synthetic inputs for API regression testing; it does not demonstrate hardware.
- Wokwi: virtual sensor signals and optional local relay for development. It cannot establish physical sensing or calibration.

The hybrid demonstration uses the ESP32 directly on a private development network and a separate local DO publisher in the existing Docker environment. Salinity is not measured and must remain unavailable. The existing Wokwi public gateway cannot access localhost; its private gateway is relevant only for virtual development. Never expose a development API or raw device keys to the internet.

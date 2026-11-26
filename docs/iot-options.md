# Nitrá | IoT environments

- Physical ESP32: DO, pH and temperature acquisition through actual probes, a registered device identity and the existing ingestion API. See the [physical device guide](../iot/esp32/physical/README.md) for the reference circuit and calibration conditions. Physical verification remains required.
- Python HTTP simulator: synthetic inputs for API regression testing; it does not demonstrate hardware.
- Wokwi: virtual sensor signals and optional local relay for development. It cannot establish physical sensing or calibration.

The physical demonstration uses the ESP32 directly on an isolated private development network. Salinity is not measured and must remain unavailable. The existing Wokwi public gateway cannot access localhost; its private gateway is relevant only for virtual development. Never expose a development API or raw device keys to the internet.

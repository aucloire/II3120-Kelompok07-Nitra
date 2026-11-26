# Nitrá | Original physical device concept

This directory preserves the earlier four-parameter conceptual design, including an EC/salinity channel, OLED and direct ADC1 input mapping. Its `architecture.svg` and `bom.csv` are historical reference material, not the current wiring guide or an as-built bill of materials.

The [physical ESP32 implementation](../physical/README.md) uses an ADS1115 for pH and a DS18B20 for temperature. Physical DO, salinity, OLED and automatic aeration are outside that configuration. Refer to the current hardware selection, calibration instructions and [pin diagram](../physical/diagrams/wiring.svg) before connecting components. No enclosure rating, sensor accuracy or physical assembly has been verified.

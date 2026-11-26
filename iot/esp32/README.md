# Nitrá | ESP32 devices

The ESP32 module provides two distinct environments. The [physical device](physical/README.md) acquires actual DO, pH and temperature from hardware and communicates with the existing REST API. The [Wokwi device](wokwi/README.md) uses virtual inputs for software development only. Its output remains simulation data.

The physical reference implementation uses an ADS1115 external ADC, which replaces the earlier direct analog GPIO concept. See the [physical wiring diagram](physical/diagrams/wiring.svg), [hardware and operation guide](physical/README.md), and [testing protocol](physical/TESTING.md). Hardware assembly and calibration have not yet been verified.

The [original concept](physical-concept/README.md) remains an architectural record. It is not the wiring guide for the three-parameter firmware. Neither implementation establishes physical aerator execution or enables automatic aeration.

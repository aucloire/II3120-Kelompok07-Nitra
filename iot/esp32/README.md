# Nitrá | ESP32 devices

The ESP32 module provides a [physical reference design](physical/README.md) for pH and temperature acquisition over a private network and a [Wokwi environment](wokwi/README.md) for virtual inputs. The latter remains simulation data. The local [DO dataset replay](../simulator/DO_REPLAY.md) or independent hosted internal publisher supplies synthetic DO in its respective environment. Sensor integration is separated from the P001 AI demonstration to preserve provenance and compatible model inputs.

The physical reference implementation uses an ADS1115 external ADC, which replaces the earlier direct analog GPIO concept. See the [physical wiring diagram](physical/diagrams/wiring.svg), [hardware and operation guide](physical/README.md) and [testing protocol](physical/TESTING.md). The documented scope comprises the reference design and software integration. Assembly, calibration and field measurement acceptance are separate verification activities.

The [original concept](physical-concept/README.md) remains an architectural record. It is not the wiring guide for the two-parameter firmware. Neither implementation establishes physical aerator execution or enables automatic aeration.

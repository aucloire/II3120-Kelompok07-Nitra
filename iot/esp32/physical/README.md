# Nitrá | Physical ESP32 device

A Wi-Fi-connected sensor node for dissolved oxygen, pH and water temperature. The firmware acquires actual electrical signals, checks local calibration conditions, synchronizes the clock, and publishes to Nitrá's existing monitoring API. It supports partial readings when an instrument is unavailable. No simulator, salinity estimation or actuator is required.

**Status:** reference hardware and firmware; assembly, calibration, target compilation and hardware acceptance remain to be verified. The supported measurement design is a supervised, near-constant-temperature freshwater bench demonstration. It is not a field-validated shrimp-pond instrument.

![Architecture](diagrams/architecture.svg)

## Hardware requirements

| Quantity | Device | Purpose / selection |
| ---: | --- | --- |
| 1 | ESP32 DevKit with ESP-WROOM-32 (classic ESP32) | 2.4 GHz Wi-Fi, USB programming, 3.3 V logic |
| 1 | ADS1115 breakout (I2C, address 0x48) | External 16-bit ADC, supply and I2C pull-ups at 3.3 V |
| 1 | DFRobot Gravity SEN0237-A DO kit | DO probe, membrane and conditioning board; analog output 0–3.0 V |
| 1 | DFRobot Gravity SEN0161-V2 pH kit | pH probe and conditioning board; analog output 0–3.0 V |
| 1 | Waterproof DS18B20, three-wire | Water temperature; verify wire colors from seller documentation |
| 1 | 4.7 kΩ resistor | Pull-up for DS18B20 DQ to 3.3 V |
| As needed | Breadboard, jumper wires, USB data cable, regulated low-voltage supply | Temporary dry electronics assembly; verify supply current and rail voltage |
| As needed | Fresh pH buffers (choose two bracketing the target and an independent check), probe storage solution, clean water, rinse containers | Calibration and probe maintenance |
| Access | Calibrated DO meter, thermometer, multimeter, reference pH buffers | Independent comparison and analog voltage checks |
| As needed | Vendor-required DO membrane/electrolyte and lab PPE | Follow manufacturer instructions under lab supervision; do not improvise chemicals |

The named sensor SKUs are the reference design, not substitutes for checking the purchased revision. A cheap TDS probe does not measure DO or salinity. The BOM excludes an OLED and aerator. Keep all conditioning boards, USB and breadboard dry; only the rated probe portions may contact water. Verify power before connecting signal pins. Use a protected low-voltage USB supply, not mains wiring near water.

Manufacturer documentation: [DO kit SEN0237-A](https://wiki.dfrobot.com/sen0237-a/), [DO calibration](https://wiki.dfrobot.com/sen0237-a/docs/22521), [pH kit SEN0161-V2](https://wiki.dfrobot.com/sen0161-v2), [ESP32 development board](https://docs.platformio.org/en/stable/boards/espressif32/esp32dev.html). Reference-meter calibration below is a deliberately limited bench method; it is not the manufacturer's full temperature compensation algorithm.

## ESP32 and sensor connections

![Logical wiring and pin assignment](diagrams/wiring.svg)

| Device terminal | Connect to | Notes |
| --- | --- | --- |
| ADS1115 VDD / GND | ESP32 3V3 / GND | Common ground in this reference circuit; verify module pull-ups are 3.3 V |
| ADS1115 SDA / SCL | GPIO21 / GPIO22 | I2C; address 0x48 with ADDR tied to GND |
| DO board A | ADS1115 A0 | Conditioned signal, not raw electrode |
| pH board A | ADS1115 A1 | Conditioned signal, not raw electrode |
| DO and pH board VCC / GND | Verified 3.3 V supply / common GND | The selected kits support 3.3 V; verify exact module and supply capacity |
| DS18B20 VDD / GND | 3V3 / GND | Powered three-wire configuration |
| DS18B20 DQ | GPIO4 | 4.7 kΩ pull-up to 3V3 |
| USB | Development laptop or regulated source | Dry, low-voltage supply and programming |

The ADS1115 is configured for ±4.096 V full-scale (`GAIN_ONE`), but **inputs must remain within its actual supply rails**. Measure both sensor outputs against ground with a multimeter before connecting to A0/A1; the expected module output is 0–3.0 V. Never connect a 5 V signal to the ADS1115 or ESP32. The diagram is a logical net map, not a board-specific pinout or PCB. Check printed labels on the purchased boards. The prior GPIO34/35/32 concept is not used by this firmware. Inspect each probe individually and then together for electrical interference; if readings shift, use separated samples for bench calibration and redesign isolation before simultaneous measurement.

## Firmware organization

| Location | Role |
| --- | --- |
| `platformio.ini` | Pinned Arduino-ESP32 development environment and dependencies |
| `include/config.h` | GPIO, ADC address, sampling and engineering tolerances |
| `include/measurement.h` | Pure calibration, range checks and API serialization |
| `include/calibration.example.h` | Disabled calibration template |
| `include/secrets.example.h` | Disabled publication template |
| `src/main.cpp` | Sensor acquisition, Serial Monitor, Wi-Fi, NTP and HTTP |
| `compose.lan.yml` | Opt-in private LAN binding for the existing backend |
| `tests/test_measurement.cpp` | Native assertions without hardware |
| `TESTING.md` | Physical protocol and evidence requirements |

## Development environment

Install [VS Code](https://code.visualstudio.com/), the PlatformIO IDE extension, Git, Python 3 and a USB driver if the ESP32 board requires one. Open this directory (`iot/esp32/physical`) as a PlatformIO project. The board target is `esp32dev`; use a classic ESP32, not an S3/C3. PlatformIO resolves OneWire, DallasTemperature, Adafruit ADS1X15 and ArduinoJson from `platformio.ini`. An internet connection is needed for dependency installation and NTP.

From the repository root in PowerShell (use the PlatformIO terminal if `pio` is not on PATH):

```powershell
pio run -d iot/esp32/physical
pio device list
pio run -d iot/esp32/physical -t upload
pio device monitor -d iot/esp32/physical -b 115200
```

Select the actual serial port with `--upload-port COM5` or `--port COM5` for the monitor if automatic detection fails. Close other serial monitors before uploading. The default configuration compiles without local credentials, displays raw readings on Serial Monitor and does not transmit anything.

## Local configuration and calibration

Create local configuration files from the disabled templates:

```powershell
Copy-Item iot/esp32/physical/include/secrets.example.h iot/esp32/physical/include/secrets.h
Copy-Item iot/esp32/physical/include/calibration.example.h iot/esp32/physical/include/calibration.h
```

Both local headers are ignored by Git. Do not overwrite an existing calibrated local header. Credentials are still compiled into the firmware image; do not distribute the binary or share the programmed board with untrusted parties. Rotate device credentials after the demonstration. Keep `publishEnabled=false` during instrument preparation and calibration. Upload the firmware and read `rawTempC`, `DO_mV` and `pH_mV` at 115200 baud. A preview is printed every five seconds. Raw voltage is not a water-quality measurement.

### Temperature verification

Compare the DS18B20 with a calibrated thermometer in well-mixed water at multiple temperatures in the intended range. Record stabilized readings, reference values, sensor identity and error. The optional `temperatureOffsetC` is the reference temperature minus the raw measurement; use it only if a constant correction is supported by comparisons. The firmware permits offsets of ±3 °C, but a large discrepancy requires investigation, not arbitrary correction. Enable `temperatureVerified` only when the documented acceptance criterion is met. Missing or implausible temperature prevents DO and pH publication as well.

### pH verification

Prepare the probe according to the vendor manual and use fresh traceable buffers. Select two values that bracket the intended bench measurements (for example pH 7 and 10, or a wider pair after checking linearity). Record stabilized ADS1115 millivolts, the buffer's actual pH at the observed temperature, and measured temperature for each reference. Rinse the probe between solutions. A third independent buffer inside the chosen interval is used to assess linearity and error. Use manufacturer-approved storage; do not store a pH electrode dry or assume this laboratory-grade probe is rated for long-term immersion.

### DO verification

Prepare the membrane and electrolyte according to the exact kit manual with lab supervision. Use an independent calibrated DO meter in two stable freshwater samples at nearly the same temperature, with distinct oxygen concentrations. Record each reference DO in mg/L, stabilized ADS1115 millivolts and temperature. An oxygenated sample and a lower-oxygen sample can be prepared in the lab without live animals. Do not assume a concentration from appearance, elapsed aeration or a fixed saturation constant. Observe the probe's flow and stabilization requirements and verify an independent intermediate reference. The reference meter must account for its own temperature, pressure and salinity settings. If access to an independent meter is unavailable, DO publication remains disabled.

### Calibration configuration

Each reference has the order `{millivolts, referenceValue, temperatureC}`. In `calibration.h` replace the zero placeholders with recorded references; set the sensor's `enabled` field to `true` only after independent checks. No example coefficients are supplied as usable calibration. The conversion interpolates linearly between the two observed voltage/reference pairs. It rejects disabled or non-finite data, implausible slopes, inadequate separation, voltages outside the calibrated interval and temperatures more than 1 °C from either reference. These conservative gates are engineering choices, not biological thresholds. They do not provide general temperature compensation or guarantee electrode accuracy.

The initial method is valid only within the experimentally verified freshwater bench interval. Do not publish brackish-water DO or extrapolate outside the calibration range. Disconnected analog probes can sometimes produce plausible voltages; the firmware cannot conclusively detect this. Independently check probe integrity, cross-interference and calibration before each session. Disable affected channels if uncertain, including when a probe is removed or a calibration condition changes. Do not interpret unavailable or omitted values as safe water.

## Backend and private network

Docker Desktop and Docker Compose v2 are required for the existing backend/database/frontend, not for compilation or ESP32 upload. Run commands from the repository root. Configure the existing `.env` according to the [project security guide](../../../docs/security.md), including `APP_ENV=development`, a strong JWT secret, and a per-device key of at least 16 characters:

```dotenv
NITRA_IOT_API_KEYS_JSON={"SEN-001":"REPLACE_WITH_A_UNIQUE_RANDOM_SECRET"}
NITRA_READING_MAX_AGE_MINUTES=15
NITRA_DEVICE_MAX_AGE_MINUTES=15
```

Generate a strong device secret locally and put the same value in `secrets.h`; never commit it or use a simulator key. The values above are configuration examples, not credentials. A five-minute publication interval with a 15-minute freshness window is the reference configuration.

Use a private Wi-Fi network or isolated hotspot shared by the laptop and ESP32. The default backend is bound to `127.0.0.1`; the LAN Compose configuration adds a second binding to the laptop's chosen private IPv4, preserving the existing localhost interface. Use `ipconfig` to identify the correct IPv4. Permit TCP 8002 only from the test device or trusted subnet via the host firewall. Do not port-forward, expose on public Wi-Fi or run against production. The firmware intentionally supports only private development HTTP; internet deployment requires a separate TLS-enabled implementation and credential management.

Use a dedicated Compose project to keep physical readings separate from simulator history. If the regular development services occupy the same ports, stop them first without deleting volumes:

```powershell
docker compose stop
$env:NITRA_LAN_IP = '192.168.1.10' # Replace with the laptop private IPv4
$env:COMPOSE_PROJECT_NAME = 'nitra-physical'
$env:COMPOSE_FILE = 'docker-compose.yml;iot/esp32/physical/compose.lan.yml'
docker compose config --quiet
docker compose up -d --build db backend frontend
docker compose exec backend alembic upgrade head
docker compose exec backend python -m app.scripts.seed_demo
docker compose exec backend python -m app.scripts.create_user --username physical-manager --role manager
Invoke-RestMethod http://localhost:8002/health
```

The first account creation is interactive; reuse that account on subsequent sessions. A dedicated project isolates named volumes, provided no simulator is run against it. If `COMPOSE_FILE` handling differs in the shell, supply `-f docker-compose.yml -f iot/esp32/physical/compose.lan.yml -p nitra-physical` explicitly for every Compose invocation. The sample assumes default ports and the root frontend API base URL points to `http://localhost:8002/api/v1`.

## Telemetry publication and dashboard

In `secrets.h`, configure `wifiSsid`, `wifiPassword`, `backendUrl` (for example `http://192.168.1.10:8002`, without a trailing slash), `pondId=P001`, `deviceId=SEN-001`, `deviceKey`, and the NTP server. Set `publishEnabled=true` only when the configured channels have documented reference checks. Rebuild and upload. The ESP32 must have reachable NTP; it suppresses transmission until the clock is synchronized and after six hours without a synchronization notification. The actual capture timestamp is UTC; no host relay or uptime timestamp is used.

![Measurement workflow](diagrams/workflow.svg)

Serial output includes raw and accepted local values, Wi-Fi/clock status, HTTP response code and server validation result. It never prints the device key. The default publication interval is 300000 ms (five minutes); preview remains five seconds. For a separate short demonstration, change `sampleIntervalMs` to 10000, recompile and use an isolated database. Restore the regular cadence for preflight. The UI polls monitoring data about every 30 seconds. A failed delivery is logged; an uncertain POST is not automatically repeated. There is no offline queue and missing readings are not reconstructed.

Open `http://localhost:5174` with demo mode disabled (`VITE_DEMO_MODE=false` or unset). Log in as the manager and select `P001`. Configure DO, pH and temperature evaluation limits using the dashboard's threshold settings. In the current UI, a valid and fresh reading needs a configured threshold to display as Normal/Warning. Use site-specific limits in real operation; any temporary bench-test limit must be labelled as a test and restored afterward. A physical threshold alert is based on measured values and is distinct from predictive risk.

The payload schema is identical to the existing monitoring API. Only available measurements are included; `sourceType=iot` and registered `deviceId` identify the node. Check `201` plus `validationStatus=valid`, then verify `GET /api/v1/ponds/P001/readings` and the **Actual (Sensor)** display using the authorized user account. Salinity has no reading in a clean database and must remain unavailable. If a channel fails, its last accepted value can remain visible until the freshness limit expires; omission is not an immediate per-channel fault report. The current device endpoint reflects recent telemetry, not an independent heartbeat. AI remains research-only until the separate integration and eligibility requirements are met.

## Troubleshooting

| Observation | Investigation |
| --- | --- |
| No upload / COM port | USB data cable, board driver, correct port, close Serial Monitor; board-specific BOOT procedure |
| `rawTempC=unavailable` | DS18B20 wiring, pull-up, one device only, probe connection |
| `DO_mV` or `pH_mV` unavailable | ADS1115 address/power, signal range, unstable voltage and wiring |
| Raw voltage present but converted reading unavailable | Check enable flag, recorded reference pairs, temperature tolerance and calibrated voltage interval |
| Clock unavailable | Confirm Wi-Fi, DNS and NTP access; inspect actual UTC time |
| HTTP negative code / timeout | Confirm LAN IP, firewall, Docker port binding and Wi-Fi client isolation; inspect history before repeating a request |
| HTTP 401 / 403 | Device-specific key mapping and development configuration |
| HTTP 422 / 409 | Registered active device and pond association, active pond, API contract |
| HTTP 201 but invalid | Check recorded timestamp, units and server plausibility limits |
| Dashboard blank | Check live mode, account, pond, thresholds, validation/freshness and frontend polling |

## Shutdown and evidence

Disconnect the ESP32 power when bench work is complete, rinse/store the probes per manufacturer guidance, and stop only the physical Compose project. Keep the data volume for evidence.

```powershell
docker compose stop
Remove-Item Env:COMPOSE_FILE, Env:COMPOSE_PROJECT_NAME, Env:NITRA_LAN_IP
```

See [testing and evidence](TESTING.md) for automated tests and the physical acceptance record. Report actual results rather than marking planned tests as successful. Device keys and Wi-Fi passwords must be removed from screenshots and logs.

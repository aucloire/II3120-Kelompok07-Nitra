# Nitrá | Physical ESP32 device

The Wi-Fi-connected sensor reference design covers pH and water temperature. Its firmware specifies electrical signal acquisition, local calibration checks, clock synchronization and publication to Nitrá's monitoring API. Partial readings represent the available channels. DO, salinity, TDS and physical actuation are outside this device scope. Synthetic DO is supplied by a [separate publisher](../../simulator/DO_REPLAY.md), never by the ESP32 firmware.

**Prototype scope:** reference hardware, firmware and private-network integration for a supervised, near-constant-temperature freshwater bench environment. Physical assembly, calibration and measurement acceptance are documented in the separate [testing protocol](TESTING.md). Compile the current firmware before uploading. The reference design is not a field-validated shrimp-pond instrument.

The P001 AI demonstration is separated from P-HYBRID to maintain repeatable synthetic model inputs and preserve sensor provenance. The optional hosted environment uses independent synthetic DO and registered ingestion interfaces. The current ESP32 reference transport uses `WiFiClient` with private-network HTTP. Direct public HTTPS transport would require a distinct secure integration and its own verification. Do not expose the development HTTP service or send device credentials over an untrusted network.

![Architecture](diagrams/architecture.svg)

## Hardware requirements

| Quantity | Device | Purpose / selection |
| ---: | --- | --- |
| 1 | ESP32 DevKit with ESP-WROOM-32 (classic ESP32) | 2.4 GHz Wi-Fi, USB programming, 3.3 V logic |
| 1 | ADS1115 breakout (I2C, address 0x48) | External 16-bit ADC, supply and I2C pull-ups at 3.3 V |
| 1 | PH-4502C module + E-201C pH electrode | 5 V reference module, conditioned analog Po output; verify exact revision |
| 2 | 10 kΩ resistors (1% recommended) | Equal-value divider between Po and ADC A1; verify measured voltage before connecting |
| 1 | Waterproof DS18B20, three-wire | Water temperature; verify wire colors from seller documentation |
| 1 | 4.7 kΩ resistor | Pull-up for DS18B20 DQ to 3.3 V |
| As needed | Breadboard, jumper wires, USB data cable, regulated low-voltage supply | Temporary dry electronics assembly; verify supply current and rail voltage |
| As needed | Fresh pH buffers (choose two bracketing the target and an independent check), probe storage solution, clean water, rinse containers | Calibration and probe maintenance |
| Access | Thermometer, multimeter, independent pH reference buffer | Independent comparison and analog voltage checks |

The named sensor SKUs are the reference design, not substitutes for checking the purchased revision. A cheap TDS probe does not measure DO or salinity. The BOM excludes an OLED and aerator. Keep all conditioning boards, USB and breadboard dry; only the rated probe portions may contact water. Verify power before connecting signal pins. Use a protected low-voltage USB supply, not mains wiring near water.

Check the PH-4502C module documentation from the actual supplier. Boards differ in output, pin labels and trim controls. The reference-divider and calibration method below must be verified before connection. See the [ESP32 board target](https://docs.platformio.org/en/stable/boards/espressif32/esp32dev.html).

## ESP32 and sensor connections

![Logical wiring and pin assignment](diagrams/wiring.svg)

| Device terminal | Connect to | Notes |
| --- | --- | --- |
| ADS1115 VDD / GND | ESP32 3V3 / GND | Common ground in this reference circuit; verify module pull-ups are 3.3 V |
| ADS1115 SDA / SCL | GPIO21 / GPIO22 | I2C; address 0x48 with ADDR tied to GND |
| PH-4502C Po | 10 kΩ upper resistor → divider node → ADS1115 A1 | Another 10 kΩ resistor connects node to GND; do not connect Po directly |
| PH-4502C VCC / GND | Verified regulated 5 V / common GND | Check the board specification; never supply 5 V to ESP32 3V3 or ADS1115 |
| PH-4502C Do/To and ADS1115 A0/A2/A3 | Not connected | Only the conditioned Po analog output is used |
| DS18B20 VDD / GND | 3V3 / GND | Powered three-wire configuration |
| DS18B20 DQ | GPIO4 | 4.7 kΩ pull-up to 3V3 |
| USB | Development laptop or regulated source | Dry, low-voltage supply and programming |

The ADS1115 uses `GAIN_ONE` (±4.096 V full scale), but its inputs must remain within the actual 3.3 V supply rails. For a verified 0–5 V PH-4502C Po output, the 10 kΩ / 10 kΩ divider nominally halves the signal (5 V becomes 2.5 V). Measure the unloaded Po and the divider node under operating conditions with a multimeter before connecting A1; ensure neither negative voltage nor voltage above the ADC rail is possible. The firmware accepts 0–3.0 V at A1. Do not connect an unknown output until its limits are established; the divider is not a universal overvoltage clamp. Calibration uses the voltage **after** the divider, not the original Po voltage. Any change in resistor network, module trim or supply requires re-verification. Keep the BNC module and electronics dry. Connect the electrode to the module BNC socket, not to GPIO. The diagram is a logical net map, not a universal board-specific pinout.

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

Both local headers are ignored by Git. For this hardware configuration, preserve a backup of older local headers and use the updated identity and disabled calibration template. The old pH calibration cannot be reused after changing the board or divider. Credentials are still compiled into the firmware image; do not distribute the binary or share the programmed board with untrusted parties. Rotate device credentials after the demonstration. Keep `publishEnabled=false` during instrument preparation and calibration. Upload the firmware and read `rawTempC` and `pH_mV` at 115200 baud. A preview is printed every five seconds. Raw voltage is not a water-quality measurement.

### Temperature verification

Compare the DS18B20 with a calibrated thermometer in well-mixed water at multiple temperatures in the intended range. Record stabilized readings, reference values, sensor identity and error. The optional `temperatureOffsetC` is the reference temperature minus the raw measurement; use it only if a constant correction is supported by comparisons. The firmware permits offsets of ±3 °C, but a large discrepancy requires investigation, not arbitrary correction. Enable `temperatureVerified` only when the documented acceptance criterion is met. Missing or implausible temperature prevents pH publication as well.

### pH verification

Prepare the probe according to the vendor manual and use fresh traceable buffers. Select two values that bracket the intended bench measurements (for example pH 7 and 10, or a wider pair after checking linearity). Record stabilized ADS1115 millivolts, the buffer's actual pH at the observed temperature, and measured temperature for each reference. Rinse the probe between solutions. A third independent buffer inside the chosen interval is used to assess linearity and error. Use manufacturer-approved storage; do not store a pH electrode dry or assume this laboratory-grade probe is rated for long-term immersion.

### Calibration configuration

Each reference has the order `{millivolts, referenceValue, temperatureC}`. In `calibration.h` replace the zero placeholders with recorded references; set the sensor's `enabled` field to `true` only after independent checks. No example coefficients are supplied as usable calibration. The conversion interpolates linearly between the two observed voltage/reference pairs. It rejects disabled or non-finite data, inadequate reference separation, voltages outside the calibrated interval and temperatures more than 1 °C from either reference. Either voltage slope direction is supported because module revisions differ; an independent buffer must confirm the actual response. These conservative gates are engineering choices, not biological thresholds. They do not provide general temperature compensation or guarantee electrode accuracy.

The initial method is valid only within the experimentally verified freshwater bench interval. Do not extrapolate outside the calibration range. Disconnected analog probes can sometimes produce plausible voltages; the firmware cannot conclusively detect this. Independently check probe integrity and calibration before each session. Disable affected channels if uncertain, including when a probe is removed or a calibration condition changes. Do not interpret unavailable or omitted values as safe water.

## Backend and private network

Docker Desktop and Docker Compose v2 run the existing backend/database/frontend, not the ESP32. Use the existing project name and user accounts. The dedicated demonstration pond isolates its readings without creating another Compose project or database volume.

Configure the root `.env` in accordance with the [security guide](../../../docs/security.md). Preserve existing secrets and mappings; add entries for the two new identities using distinct randomly generated keys of at least 16 characters:

```dotenv
APP_ENV=development
NITRA_IOT_API_KEYS_JSON={"SEN-HYBRID-001":"REPLACE_WITH_PHYSICAL_KEY"}
NITRA_SIMULATION_API_KEYS_JSON={"SIM-DO-001":"REPLACE_WITH_REPLAY_KEY"}
NITRA_READING_MAX_AGE_MINUTES=15
NITRA_DEVICE_MAX_AGE_MINUTES=15
NITRA_LAN_IP=192.168.1.10
```

The JSON examples illustrate the additional entries, not replacement maps when other identities already exist. Generate two distinct secrets with `python -c "import secrets; print(secrets.token_hex(32))"`. Keep the physical key in `secrets.h` and replay key on the development laptop only. Use a trusted private Wi-Fi network with the ESP32 and laptop connected. Replace `NITRA_LAN_IP` with the active private IPv4 from `ipconfig`; use a restricted firewall rule for TCP 8002, never internet port forwarding. This HTTP implementation is for private development only.

From the repository root, use the same Compose project name shown in `docker compose ls --all`. If you have additional Compose files for AI, retain them in the invocation. Start the regular services and register the dedicated demonstration pond:

```powershell
docker compose up -d --build
docker compose exec backend alembic upgrade head
docker compose exec backend python -m app.scripts.seed_hybrid
```

No new user account is required if manager/operator accounts already exist. The registration creates `P-HYBRID` and `SEN-HYBRID-001`, without inserting readings or an aerator. When the board is ready, add the existing LAN configuration to the same project (use the actual project name if it differs from the default):

```powershell
docker compose -f docker-compose.yml -f iot/esp32/physical/compose.lan.yml config --quiet
docker compose -f docker-compose.yml -f iot/esp32/physical/compose.lan.yml up -d --no-deps --force-recreate backend
Invoke-RestMethod http://localhost:8002/health
```

Both localhost and the selected LAN address must reach the same backend. Do not set a new Compose project name or delete volumes. If previous sessions set `COMPOSE_FILE` or `COMPOSE_PROJECT_NAME`, check the existing containers and use the correct project explicitly rather than creating another one.

## Telemetry publication and dashboard

In `secrets.h`, configure `wifiSsid`, `wifiPassword`, `backendUrl` (for example `http://192.168.1.10:8002`, without a trailing slash), `pondId=P-HYBRID`, `deviceId=SEN-HYBRID-001`, `deviceKey`, and the NTP server. Set `publishEnabled=true` only when the configured channels have documented reference checks. Rebuild and upload. The ESP32 must have reachable NTP; it suppresses transmission until the clock is synchronized and after six hours without a synchronization notification. The actual capture timestamp is UTC; no host relay or uptime timestamp is used.

![Measurement workflow](diagrams/workflow.svg)

Serial output includes raw and accepted local values, Wi-Fi/clock status, HTTP response code and server validation result. It never prints the device key. The default publication interval is 300000 ms (five minutes); preview remains five seconds. For a short demonstration, change `sampleIntervalMs` to 10000 and recompile; use the dedicated demonstration pond. Restore the regular cadence for preflight. The UI polls monitoring data about every 30 seconds. A failed delivery is logged; an uncertain POST is not automatically repeated. There is no offline queue and missing readings are not reconstructed.

Open `http://localhost:5174` with demo mode disabled (`VITE_DEMO_MODE=false` or unset). Log in as the manager and select `P-HYBRID`. Configure pH and temperature evaluation limits, plus a separately labelled synthetic DO demonstration threshold using the dashboard's threshold settings. In the current UI, a valid and fresh reading needs a configured threshold to display as Normal/Warning. Use site-specific limits in real operation; any temporary bench-test limit must be labelled as a test and restored afterward. A pH or temperature threshold alert is based on measured values; DO threshold events are synthetic demonstrations only. Do not enable UI design preview mode.

The payload schema is identical to the existing monitoring API. Only available measurements are included; `sourceType=iot` and registered `deviceId` identify the node. Check `201` plus `validationStatus=valid`, then verify `GET /api/v1/ponds/P-HYBRID/readings` and the **Actual (Sensor)** display using the authorized user account. Salinity and TDS are not acquired. DO is provided only by the separate synthetic publisher. If a channel fails, its last accepted value can remain visible until the freshness limit expires; omission is not an immediate per-channel fault report. The current device endpoint reflects recent telemetry, not an independent heartbeat. AI remains research-only until the separate integration and eligibility requirements are met.

## Troubleshooting

| Observation | Investigation |
| --- | --- |
| No upload / COM port | USB data cable, board driver, correct port, close Serial Monitor; board-specific BOOT procedure |
| `rawTempC=unavailable` | DS18B20 wiring, pull-up, one device only, probe connection |
| `pH_mV` unavailable | ADS1115 address/power, signal range, unstable voltage and wiring |
| Raw voltage present but converted reading unavailable | Check enable flag, recorded reference pairs, temperature tolerance and calibrated voltage interval |
| Clock unavailable | Confirm Wi-Fi, DNS and NTP access; inspect actual UTC time |
| HTTP negative code / timeout | Confirm LAN IP, firewall, Docker port binding and Wi-Fi client isolation; inspect history before repeating a request |
| HTTP 401 / 403 | Device-specific key mapping and development configuration |
| HTTP 422 / 409 | Registered active device and pond association, active pond, API contract |
| HTTP 201 but invalid | Check recorded timestamp, units and server plausibility limits |
| Dashboard blank | Check live mode, account, pond, thresholds, validation/freshness and frontend polling |

## Shutdown and evidence

Disconnect the ESP32 power when bench work is complete, rinse/store the probes per manufacturer guidance, and stop the DO publisher with Ctrl+C. Keep the main Docker environment and database volume for evidence. To remove the temporary LAN exposure, recreate the backend using the original Compose files and the existing project name (`docker compose up -d --no-deps --force-recreate backend` with the normal configuration).

See [testing and evidence](TESTING.md) for automated tests and the physical acceptance record. Report actual results rather than marking planned tests as successful. Device keys and Wi-Fi passwords must be removed from screenshots and logs.

# Nitrá ESP32 virtual device (Wokwi)

[Open the Wokwi project](https://wokwi.com/projects/481620929288222721).

This virtual device demonstrates a possible sensor-node interface. It is not tested physical firmware. By default it prints JSON to the Serial Monitor. Optional local HTTP forwarding remains simulation-only and never controls an aerator. For the integrated software prototype with trained forecasts and a software controller, follow the [AI demonstration guide](../../../ai/demo/README.md).

## Project files

- `diagram.json`: ESP32 DevKit V1, virtual DS18B20, three slide potentiometers representing DO, pH and salinity, a DO-decline button, SSD1306 OLED and a red demonstration LED.
- `sketch.ino`: virtual measurements, OLED display, LED behavior and Serial Monitor JSON.
- `libraries.txt`: OneWire, DallasTemperature, Adafruit GFX Library and Adafruit SSD1306.

The potentiometers map analog positions linearly onto illustrative scales. The DO, pH and salinity values are not calibrated probe readings. The DS18B20 is also emulated by Wokwi.

## Browser operation

1. Open the linked project or create a [new Wokwi ESP32 project](https://wokwi.com/projects/new/esp32).
2. Copy the repository's `diagram.json` and `sketch.ino` into the matching editor tabs.
3. Add OneWire, DallasTemperature, Adafruit GFX Library and Adafruit SSD1306 via Library Manager or use `libraries.txt`.
4. Select **Start Simulation**. Inspect the OLED and Serial Monitor. Lower **potDO** to illuminate the demonstration LED and raise it to turn the LED off. Press **Demo DO decline** or **D** to decrease synthetic DO over approximately 30 seconds to 2.4 on the illustrative scale. The LED lights below the demonstration value of 3.5. Press D again to return to slider control. Select DS18B20 to change virtual temperature.
5. Save your own copy if you need a shareable project URL.

The files target the browser editor. Wokwi for VS Code requires separate firmware and `wokwi.toml` configuration. Its private gateway can support HTTP mode when configured.

## Virtual pin mapping

| Virtual component | ESP32 pin | Purpose |
|---|---|---|
| DS18B20 DQ | GPIO4 | 1-Wire with 4.7 kΩ pull-up to 3V3 |
| DO slider SIG | GPIO34 | ADC1 analog proxy, not a probe |
| pH slider SIG | GPIO35 | ADC1 analog proxy, not a probe |
| EC/salinity slider SIG | GPIO32 | ADC1 analog proxy, not physical EC |
| OLED SDA/SCL | GPIO21 / GPIO22 | I2C 0x3C |
| Indicator LED | GPIO2 | 330 Ω resistor, illustrative low DO only |
| DO decline button | GPIO25 | `INPUT_PULLUP` to GND, toggles the synthetic scenario |

The three sliders use ADC1. This circuit is a virtual wiring illustration. The separate [physical reference implementation](../physical/README.md) uses an ADS1115 and DS18B20 for pH and temperature only. Do not use the Wokwi pin mapping to wire physical pH, DO or salinity probes. The original broader concept is retained in [physical-concept](../physical-concept/README.md) and its [diagram](../physical-concept/architecture.svg). Physical assembly, electrical protection, calibration, safe power, enclosure and field acceptance remain required.

## Preview contract and evidence

The Serial Monitor prints `nitra_wokwi_preview_v1` JSON with `sourceType=simulation`, `sourceIdentifier=WOKWI-001`, and `uptimeMs`. It intentionally lacks a timezone-aware `recordedAt` and is not a valid ingestion payload. Never invent a historical timestamp or relabel it as `iot`.

For a short virtual demonstration, show the four virtual OLED values, the D-button decline and red LED, the slider changes, and the virtual temperature control. Capture the circuit, OLED, changing indicators and Serial Monitor output without credentials. Report only tests actually executed. These observations are not AI forecasts, sensor calibration or physical aeration.

## Optional local HTTP relay

Use the relay only against an isolated local regression database with `APP_ENV=development`. Prepare it using the [HTTP simulator setup](../../simulator/README.md). The examples target P001 with `WOKWI-001`. Do not populate the active integrated AI P001 history with Wokwi frames, and do not send them to P-HYBRID. The [legacy HTTP simulator](../../simulator/README.md) and [scenario simulator](../../simulator/SCENARIOS.md) have the same isolation requirement.

The flow is `Wokwi ESP32 → local Python relay (localhost:8765) → POST /api/v1/ponds/P001/readings`. The relay validates preview identity, parameters and units, then timestamps the observation at the laptop in UTC. Source identity remains `simulation` and `WOKWI-001`. The backend key never belongs in the sketch. A threshold alert may be triggered by valid synthetic readings in the test pond. No operational AI forecast or automatic aerator command is produced by this relay.

### Browser snapshot forwarding

The browser's [public IoT gateway](https://docs.wokwi.com/guides/esp32-wifi) cannot access the laptop's localhost. Use manual snapshot forwarding if private gateway access is unavailable.

- Keep `#define NITRA_RELAY_ENABLED 0` in `sketch.ino` and start simulation.
- Copy a JSON line beginning with `{"kind":"nitra_wokwi_preview_v1"` into `wokwi-serial.txt` in Downloads. A full Serial Monitor capture under 1 MB is also accepted. The parser selects only the last JSON frame.
- From the repository root, install the HTTP dependency and preview without network transmission:

```powershell
python -m pip install -r iot/simulator/requirements.txt
python -m iot.esp32.wokwi.bridge --file "$HOME\Downloads\wokwi-serial.txt"
```

Configure the local `NITRA_SIMULATION_API_KEY` to match `NITRA_INGEST_API_KEY` or the source-specific `WOKWI-001` mapping. Never put the key in the sketch or a CLI argument. With the isolated development backend running, explicitly send one snapshot:

```powershell
python -m iot.esp32.wokwi.bridge --file "$HOME\Downloads\wokwi-serial.txt" --send --pond-id P001
```

The sender forwards only the last frame once, not the full capture history. Repeat with a new snapshot to show a changed reading.

### Live private gateway forwarding

Use a configured Private IoT Gateway that can reach `host.wokwi.internal` from Wokwi. Check private-gateway availability and access requirements in the current Wokwi documentation. See the [Wi-Fi guide](https://docs.wokwi.com/guides/esp32-wifi) and [VS Code configuration](https://docs.wokwi.com/vscode/project-config) for requirements.

Change only `#define NITRA_RELAY_ENABLED 0` to `1` in `sketch.ino`. Configure the isolated development backend, demo pond and `NITRA_SIMULATION_API_KEY`. If source-specific keys are configured, include `WOKWI-001`. Do not embed keys or public backend URLs in the sketch.

In a separate PowerShell terminal at the repository root:

```powershell
# Start a preview relay without sending to the database.
python -m iot.esp32.wokwi.bridge --port 8765

# Stop the preview with Ctrl+C before enabling forwarding.
python -m iot.esp32.wokwi.bridge --send --port 8765 --pond-id P001
```

Enable the private gateway and start simulation. The ESP32 joins `Wokwi-GUEST` and sends a POST to `http://host.wokwi.internal:8765/telemetry` approximately every 7.5 seconds. `NITRA RELAY: HTTP status 200` indicates relay acceptance. Preview mode also responds with 200 without forwarding, so verify `--send` and inspect stored history and `sourceIdentifier=WOKWI-001` using the dashboard or authenticated history endpoint. Stop the relay with Ctrl+C and run `Remove-Item Env:NITRA_SIMULATION_API_KEY` after use.

## Relay safety and testing

The relay binds only to `127.0.0.1`, accepts small JSON POST requests to `/telemetry`, and rejects non-simulation identities, wrong units, device timestamps, duplicate frames and overly frequent submissions. It reads the host key only for explicit forwarding. There is no strong Wokwi-to-relay authentication. Use only a trusted development laptop, never expose or forward port 8765 to the internet, and do not automatically resend after an ambiguous timeout. Rapid virtual frames cannot satisfy five-minute inference cadence or establish hardware accuracy.

```powershell
python -m unittest discover -s iot/esp32/wokwi/tests -v
python -m unittest discover -s iot/simulator/tests -v
```

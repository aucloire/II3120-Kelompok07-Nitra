# Nitrá | IoT verification and evidence

Software verification and physical acceptance establish different properties. Native and simulator tests exercise code with controlled input. Docker tests exercise the ingestion API and database with synthetic input. The hardware protocol defines a separate supervised verification environment with reference instruments and a running application. The following hardware cases retain their recorded execution statuses. Hosted software access and independent synthetic DO are additional demonstration capabilities, not substitutes for these acceptance cases.

## Automated verification

Run from the repository root. Native C++ tests use a C++11 compiler such as GCC (on Windows, install an appropriate MinGW/MSYS2 compiler or run in WSL). No Docker, Wi-Fi or hardware is required:

```powershell
g++ -std=c++11 -Wall -Wextra -Werror -pedantic -Iiot/esp32/physical/include iot/esp32/physical/tests/test_measurement.cpp -o "$env:TEMP\nitra-measurement-test.exe"
if ($LASTEXITCODE -eq 0) { & "$env:TEMP\nitra-measurement-test.exe" }
```

The executable returns 0 when all assertions pass; a nonzero exit indicates failure. The assertions cover disabled calibration, temperature sentinels, non-finite and out-of-range values, reference separation and either slope direction, interpolation boundaries, missing input, exact JSON units and identity, timestamps and omission of unavailable parameters. All numeric test fixtures are synthetic and must not be used as calibration references.

For a host without GCC, an optional Docker-based native test uses the same source files with a temporary executable inside the container (Docker Desktop must be running):

```powershell
docker run --rm --mount "type=bind,source=$((Get-Location).Path),target=/workspace,readonly" -w /workspace gcc:13 bash -lc 'g++ -std=c++11 -Wall -Wextra -Werror -pedantic -Iiot/esp32/physical/include iot/esp32/physical/tests/test_measurement.cpp -o /tmp/nitra-test && /tmp/nitra-test'
```

Compile the ESP32 target with PlatformIO (`pio run -d iot/esp32/physical`). This is a separate check from the native test; compilation alone does not verify wiring, ADC behavior, probe accuracy or network communication.

Offline Python tests, including the DO publisher (install the existing simulator dependencies first):

```powershell
python -m pip install -r iot/simulator/requirements.txt
python -m unittest discover -s iot/simulator/tests -v
python -m unittest discover -s iot/esp32/wokwi/tests -v
python -m unittest discover -s iot/tests -v
```

Existing HTTP integration test uses a disposable PostgreSQL database and a synthetic client. Run in the normal development environment:

```powershell
docker compose -f docker-compose.yml -f iot/e2e/compose.e2e.yml run --build --rm backend-iot-e2e
```

Optional backend regression suite against its configured test environment:

```powershell
docker compose up -d db backend
docker compose exec backend pytest -q
```

## Physical test conditions

Use the [hardware and operation guide](README.md), the dedicated clean demonstration pond, dry low-voltage electronics, freshwater samples without animals, a multimeter, thermometer, independent pH reference and fresh buffers. Record board model/serial, sensor and ADC revisions, firmware Git commit, configured sampling interval, calibration date, reference equipment IDs and relevant environmental conditions. Do not use actual livestock for deliberate threshold changes. Never publish before independent verification of the affected sensor.

The following numerical limits are **proposed prototype acceptance criteria**, not manufacturer accuracy guarantees or biological limits. Agree on them before executing the tests; record any justified change. For pH, stay inside the recorded voltage and temperature intervals. Take at least three stabilized comparisons per independent reference, record each error and check for stable readings. If accuracy cannot be established, keep the relevant sensor disabled.

## Hardware acceptance record

| ID / scenario | Procedure and input | Expected result / acceptance | Actual result | Status | Evidence ID |
| --- | --- | --- | --- | --- | --- |
| HW-01 Electrical assembly | With power off inspect wiring; power boards, measure rails and each analog output before ADC connection | 5 V pH board; 3.3 V ADC/logic; divider output within 0–3.0 V; no overheating, shorts or wet electronics | — | Not run | — |
| HW-02 Temperature | Compare DS18B20 with reference at two or more temperatures in intended range | Absolute error ≤0.5 °C at each comparison; failed sensor omitted | — | Not run | — |
| HW-03 pH | Calibrate with two buffers; compare an independent buffer inside the interval | Absolute error ≤0.2 pH units; stable readings; record reference temperature | — | Not run | — |
| HW-05 Voltage conditioning | Measure Po and divider node with pH references and verify supply rails before connection | Node within 0–3.0 V, nominal half-voltage; stable signal, no direct 5 V connection | — | Not run | — |
| HW-06 Preview and calibration gate | Boot with publication disabled and invalid/disabled calibration; inspect Serial Monitor and database | Raw values visible; no POST; no fabricated converted measurements | — | Not run | — |
| HW-07 Network and time | Enable verified channels and correct key; connect to private Wi-Fi, compare UTC capture time to laptop | Connected; NTP synchronized; recorded timestamp within 5 s of reference clock; no transmission before sync | — | Not run | — |
| HW-08 Physical ingestion | Observe actual reading, HTTP response, database history | HTTP 201 + valid, registered SEN-HYBRID-001 and sourceType=iot, PH/TEMPERATURE only | — | Not run | — |
| HW-09 Dashboard | Configure threshold limits and select P-HYBRID in live mode; change measured temperature within verified range | Actual (Sensor) displayed; value matches history and updates after publication/UI refresh; salinity unavailable | — | Not run | — |
| HW-10 Actual alert | Configure a temporary bench threshold that a genuine valid measured value crosses; publish and inspect alert | Actual alert generated, distinct from predictive risk; restore threshold afterward | — | Not run | — |
| HW-11 Partial and unavailable | Disable one analog channel after disconnecting it safely; test temperature removal; do not remove wires while powered | Only verified available values sent; temperature failure suppresses analog conversions; no empty POST; old values become stale after configured limit | — | Not run | — |
| HW-12 Connectivity interruption | Disconnect network, inspect Serial Monitor and timestamps, restore network | No false successful upload; reconnection; no replay or fabricated history; fresh telemetry resumes | — | Not run | — |
| HW-13 Authentication | Use a temporary wrong device key in local configuration, then restore valid key | 401 and no accepted reading with wrong key; valid identity succeeds after restore | — | Not run | — |
| HW-14 Calibration boundary | Change water temperature or reference condition outside verified interval without livestock | pH omitted, no extrapolation; temperature may remain available | — | Not run | — |
| HW-15 Stored history | Collect ≥3 hours at five-minute cadence and run preflight for PH and TEMPERATURE separately | Physical identity and cadence documented; flags reported as returned; no automatic deployment authorization | — | Not run | — |

For HW-11, a disconnected analog probe can still yield a plausible voltage. Disabling the affected channel is an operator control, not proof of automatic probe detection. Record this limitation and the stale-data delay. Physical DO and salinity tests are outside this prototype scope. If a necessary test cannot be performed, mark Blocked and explain why rather than Pass.

## Synthetic DO demonstration record

These scenarios do not establish sensor accuracy or field prediction performance. Run the [DO replay](../../simulator/DO_REPLAY.md) only in development. Use the existing manager to configure a demonstration minimum of 4.0 mg/L on `P-HYBRID`; this is a software-test threshold, not a pond management recommendation.

| ID / scenario | Procedure and input | Expected result | Actual result | Status | Evidence ID |
| --- | --- | --- | --- | --- | --- |
| SIM-01 Provenance | Start replay and inspect API history | Only DO, sourceType=simulation, sourceIdentifier=SIM-DO-001 | — | Not run | — |
| SIM-02 Threshold | Replay normal, decline and recovery sequence | Demo warning activates below threshold and resolves after recovery; no operational DO recommendation | — | Not run | — |
| SIM-03 Concurrent acquisition | Publish physical pH and temperature while replay runs | Separate source identity per parameter; no salinity or TDS data | — | Not run | — |
| SIM-04 Source constraints | Send unexpected parameter/source to dedicated pond using authorized test credentials | HTTP 422, no unexpected measurement persisted | — | Not run | — |
| SIM-05 Cadence | Inspect five-second replay and five-minute replay separately | Actual replay UTC timestamps; accelerated history not accepted as five-minute input | — | Not run | — |
| SIM-06 Safety and AI | Inspect demonstration banner and AI availability | Synthetic DO not presented as physical or actionable; no aerator registered, no deployment authorization | — | Not run | — |

## Calibration record

| Sensor / serial | Reference instrument or buffer | Reference value and unit | Raw reading (mV or °C) | Temperature (°C) | Corrected result | Absolute error | Date / operator |
| --- | --- | --- | --- | --- | --- | --- | --- |
| — | — | — | — | — | — | — | — |

Duplicate rows for each calibration point and independent comparison. Record the actual coefficients from the local header without including credentials. Record the reference-water type, instrument calibration validity, stabilization time and whether the temperature and pH probes were immersed. Retain both successful and unsuccessful comparisons.

## Evidence retention

For each test record the test ID, date/time, Git commit, environment, actual result, Pass/Fail/Blocked status and linked evidence. Suggested local storage is `docs/evidence/iot-physical/` (ignored by Git). Keep photographs of wiring and immersed probe tips, reference meter comparisons, sanitized serial output, API response/history and dashboard screenshots. Record any discrepancy between expected and actual results and the corrective action. Physical readings, simulation and manual records must remain distinguishable. No hardware or AI accuracy claim follows from automated software success alone.

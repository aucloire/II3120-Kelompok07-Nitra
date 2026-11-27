# Nitrá | Internet of Things

The IoT module establishes the acquisition and integration path for water-quality measurements. Its ESP32 reference design specifies pH and temperature acquisition, timestamped observations and communication with FastAPI over a private Wi-Fi network. The backend validates, stores and evaluates measurements while the dashboard preserves source identity, status and history.

The [integrated software demonstration](../ai/demo/README.md) uses P001 with synthetic DO, pH and temperature from `SIM-DEMO-001` to exercise a controlled forecasting and decision-support workflow. P-HYBRID is a separate sensor integration environment. It reserves physical pH and temperature for `SEN-HYBRID-001` and synthetic DO for `SIM-DO-001`. This separation maintains repeatable AI inputs and enables independent assessment of acquisition, sensor calibration and provenance. The legacy HTTP and Wokwi simulators remain isolated regression tools.

**Prototype scope:** reference firmware, circuit design and software integration for a supervised freshwater bench environment. Physical measurement verification follows the separate hardware acceptance protocol. DO is explicitly synthetic, and salinity and TDS are outside the physical measurement scope. The firmware does not generate substitute values or operate an aerator. The optional hosted environment demonstrates independent synthetic DO and the backend ingestion interface. Direct ESP32-to-cloud HTTPS transport is outside the current firmware reference scope.

![Nitrá physical IoT architecture](esp32/physical/diagrams/architecture.svg)

## Repository organization

| Location | Purpose |
| --- | --- |
| [`esp32/physical/`](esp32/physical/README.md) | Physical ESP32 firmware, hardware selection, wiring, calibration, network setup and operation |
| [`esp32/physical/TESTING.md`](esp32/physical/TESTING.md) | Software verification and physical acceptance protocol |
| [`esp32/wokwi/`](esp32/wokwi/README.md) | Virtual ESP32 and relay for development only |
| [`esp32/physical-concept/`](esp32/physical-concept/README.md) | Earlier four-parameter design, retained for traceability |
| [`simulator/`](simulator/README.md) | DO-only dataset replay and legacy synthetic telemetry for regression testing |
| [`telemetry_preflight.py`](telemetry_preflight.py) | Read-only history quality and source-identity inspection |
| [`tests/`](tests/) and [`e2e/`](e2e/) | Automated telemetry and HTTP integration tests |

## Physical devices and operation

The reference configuration uses an ESP32 DevKit with an ADS1115 ADC, a PH-4502C conditioning module with E-201C electrode, voltage conditioning and a waterproof DS18B20. An external ADC acquires the conditioned pH signal. The DS18B20 communicates over 1-Wire. The ESP32 publishes only enabled, locally checked measurements, using its NTP-synchronized clock. Unavailable parameters are omitted rather than replaced with constants or simulation.

![ESP32 pin configuration](esp32/physical/diagrams/wiring.svg)

![ESP32 measurement workflow](esp32/physical/diagrams/workflow.svg)

The [physical implementation guide](esp32/physical/README.md) includes the bill of materials, electrical limits, firmware configuration, calibration, Docker network configuration, upload commands and troubleshooting. Use VS Code with PlatformIO for the pinned Arduino-framework environment. Arduino IDE remains useful for isolated vendor sensor examples.

## Integration contract

| Field | Physical configuration |
| --- | --- |
| Endpoint | `POST /api/v1/ponds/{pondId}/readings` |
| Authentication | `X-Device-Key` with a device-specific secret |
| Source | `sourceType=iot`, registered `deviceId=SEN-HYBRID-001` (pond `P-HYBRID`) |
| Timestamp | UTC ISO 8601 with `Z` from the synchronized device clock |
| DO | Only from `sourceType=simulation`, `sourceIdentifier=SIM-DO-001`, `mg/L` |
| pH | `PH`, JSON `null` unit |
| Temperature | `TEMPERATURE`, `°C` |
| Salinity | Not published by the physical node |

The backend accepts one to four distinct parameters. The physical node submits at most two. HTTP `201` means the request was stored, not necessarily that it is valid. Check `validationStatus`. Physical provenance and calibration require independent evidence even for a valid response. Source identifiers for simulation and manual input must not be substituted for registered physical device identity. See the [integration contract](../docs/integration-contracts.md).

## Telemetry quality inspection

The preflight program inspects stored history with an operator/manager Bearer token, not the ingestion key. It never sends POST requests or creates predictions. From the repository root, install the HTTP client and authenticate interactively (use the configured backend port):

```powershell
python -m pip install -r iot/simulator/requirements.txt
$username = Read-Host 'Username operator/manager'
$securePassword = Read-Host 'Password' -AsSecureString
$password = [System.Net.NetworkCredential]::new('', $securePassword).Password
$body = @{username = $username; password = $password} | ConvertTo-Json
$env:NITRA_MONITORING_TOKEN = (Invoke-RestMethod `
  -Uri 'http://localhost:8002/api/v1/auth/login' `
  -Method Post -ContentType 'application/json' -Body $body).accessToken
Remove-Variable password, body, securePassword
```

With the dedicated demonstration pond and a five-minute publication interval, collect at least three hours of history (37 observations per continuously available parameter). Inspect each implemented parameter independently:

```powershell
foreach ($parameter in @('PH', 'TEMPERATURE')) {
  python -m iot.telemetry_preflight --pond-id P-HYBRID --parameter $parameter `
    --interval-minutes 5 --expected-source-type iot --expected-source-id SEN-HYBRID-001 `
    --output "ai/artifacts/forecasting/iot-preflight-$parameter.json"
}
Remove-Item Env:NITRA_MONITORING_TOKEN
```

The 60-minute cadence is also supported with `--interval-minutes 60 --max-age-minutes 75`. The history window must match the actual device cadence. A short demonstration interval does not satisfy either cadence. `ALL` includes salinity, which is not measured here. The quality inspection uses at most 100 readings per parameter, checks six consecutive recent values and requires contextual history. Missing, stale, mixed-source, inconsistent or suspicious input can remain degraded or unavailable. Even a structurally ready history does not establish calibration, deployment eligibility or an operational prediction. The research AI model is not automatically enabled by physical telemetry.

## Verification

| Verification | Where it runs | What it establishes |
| --- | --- | --- |
| Native C++ tests | Development computer | Calibration math, rejection logic and JSON contract |
| Firmware compilation | PlatformIO | Target build and dependency compatibility |
| Existing Python unit tests | Development computer | Simulator and preflight behavior |
| Existing HTTP integration tests | Docker | FastAPI and PostgreSQL ingestion with synthetic inputs |
| Physical acceptance | ESP32, probes, reference instruments and backend | Wiring, actual sensing, calibration, connectivity, source identity and live display |

See [testing and evidence](esp32/physical/TESTING.md) for commands, expected results and unexecuted hardware test records. Synthetic test results are not physical evidence.

## Synthetic DO demonstration

The [DO dataset and replay guide](simulator/DO_REPLAY.md) describes the 37-point synthetic time series and local publisher. In local development, the physical node and replay publisher use separate identities and keys. In the additional hosted environment, an authenticated request to `/api/v1/demo/tick?pondId=P-HYBRID` triggers the independent internal DO publisher when enabled. This is an illustrative periodic signal at a nominal five-minute cadence, not the 37-point replay or a prediction from physical channels. The two environments must use separate histories. The hosted publisher does not generate forecasts or aerator commands. General HTTP and Wokwi simulators remain reserved for isolated regression testing.

Use the existing manager/operator accounts. Salinity and TDS are excluded. No dummy values are inserted. Synthetic DO threshold events are demonstration evidence only and do not generate operational aeration recommendations. No prediction eligibility checks are bypassed.

## Limitations

The prototype is restricted to its measured calibration interval, verified temperature range and freshwater bench conditions. Physical DO and salinity accuracy cannot be assessed because neither sensor is installed. Continuous pH probe immersion must be assessed against the purchased electrode specifications. No physical safety certification, production reliability, automatic aeration or AI operational readiness is claimed.

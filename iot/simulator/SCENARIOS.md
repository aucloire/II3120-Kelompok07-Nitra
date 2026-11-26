# Nitrá scenario-based telemetry simulator

`python -m iot.simulator.scenarios` provides heuristic synthetic curves for visualization and contract testing. These curves are not physical sensor observations, training labels, ground truth, evidence of model accuracy, or a calibrated oxygen/aeration model. The [HTTP simulator](README.md) is also available. For a live AI demonstration with correctly spaced stored readings, use the [integrated scenario runner](../../ai/demo/README.md).

## Offline preview

Generate a three-hour illustrative curve without sending POST requests. From the repository root:

```powershell
python -m iot.simulator.scenarios `
  --scenario oxygen_decline `
  --count 37 --cadence-minutes 5 `
  --output ai/artifacts/forecasting/scenario-oxygen-decline.json

# Inspect DO from the beginning to the end of the preview.
$demo = Get-Content ai/artifacts/forecasting/scenario-oxygen-decline.json -Raw | ConvertFrom-Json
$demo.samples | ForEach-Object {
  $sample = $_
  $do = $sample.measurements | Where-Object parameterCode -eq 'DO'
  [pscustomobject]@{ Time = $sample.recordedAt; DO = $do.value }
} | Format-Table
```

Preview generates exactly 37 synthetic points on a five-minute grid ending at the current UTC slot. The JSON includes `synthetic: true`, `replayOnly: true`, and `sourceType: simulation`. It can illustrate the scenario, but it is not an observed sensor history. Generated output under `ai/artifacts/` is ignored by Git. Supported preview cadences are 5 and 60 minutes. The optional `--as-of` accepts an ISO 8601 timestamp with an offset for preview only. Preview performs no resampling, inference, or HTTP requests.

## Available scenarios

| `--scenario` | Illustrated behavior | Interpretation |
|---|---|---|
| `stable` | Small DO, pH, temperature and salinity fluctuations | Illustrative baseline, not proof of safe water quality |
| `oxygen_decline` | DO approximately 6.6 to 2.5 across 37 points, with slowly rising temperature | Hypothetical risk, not a validated biological limit |
| `oxygen_recovery` | DO approximately 2.5 to 6.2 | Illustrative recovery, not evidence of aerator operation |
| `sensor_dropout` | DO omitted from some readings while other parameters remain present | Missing data must not be treated as zero |
| `sensor_flatline` | DO fixed at exactly 5.08 | Illustrative anomaly, not proof of safe conditions |
| `sensor_out_of_range` | One DO value of -1 | The backend should mark the reading invalid |

Values are deterministic functions of sample index and sample count. Changing the cadence changes timestamps only, not the calibration of a physical process. The dropout scenario still produces valid pH, temperature and salinity inputs.

## Optional live HTTP regression

Prepare an isolated local regression database using the [HTTP simulator setup](README.md). Do not target the active integrated AI P001 history or P-HYBRID. The example source `SIM-001` is not the integrated scenario source `SIM-DEMO-001`.

`--send` explicitly enables HTTP POST. It uses actual current timestamps rather than the historical preview timestamps. The sending interval is real seconds. Configure `NITRA_SIMULATION_API_KEY` as described in the [HTTP simulator guide](README.md), then run:

```powershell
python -m iot.simulator.scenarios --send `
  --scenario oxygen_decline --pond-id P001 --source-id SIM-001 `
  --count 3 --interval-seconds 2
```

Three samples two seconds apart are not a five-minute time series and will fail a five-minute quality preflight. Use preview for quick visualization and an isolated HTTP test for ingestion. Collecting 37 real five-minute samples requires approximately three hours. Never falsify timestamps to make preflight pass. Live sending is restricted to localhost development. Check `validationStatus` even on HTTP 201. The sender does not retry an ambiguous timeout.

## Testing

```powershell
python -m unittest discover -s iot/simulator/tests -v
```

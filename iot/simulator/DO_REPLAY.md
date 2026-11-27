# Nitrá | Synthetic dissolved oxygen demonstration

The physical reference design covers pH and temperature. This local publisher provides a hand-authored synthetic DO scenario to exercise software monitoring and threshold behavior independently of sensor acquisition. It does not measure oxygen or predict future water quality. Salinity and TDS are outside the prototype scope.

The additional hosted environment uses a separate internal DO publisher on P-HYBRID. It generates an independent periodic signal and is not a replay of this dataset. This script targets local development only. Do not run it against the hosted database or mix it with the hosted publisher.

## Dataset

[`datasets/synthetic_do.csv`](datasets/synthetic_do.csv) contains 37 observations at nominal five-minute intervals across three hours, representing normal DO, decline, low DO and recovery. Values are illustrative, not observations from a pond, an aquaculture process model or training labels. `elapsed_seconds` describes the scenario timeline; `do_mg_l` is the synthetic DO value. No additional water-quality parameter is generated.

## Configuration

Use the existing development Docker project, database and manager/operator accounts. Follow the [physical node guide](../esp32/physical/README.md) for `.env`, LAN access and registration. Configure the `SIM-DO-001` entry in `NITRA_SIMULATION_API_KEYS_JSON` using a distinct secret, recreate the backend after `.env` changes, and run:

```powershell
docker compose exec backend python -m app.scripts.seed_hybrid
python -m pip install -r iot/simulator/requirements.txt
python -m iot.simulator.replay_do
```

Preview is the default; it validates the CSV and prints the first payload without HTTP. In the dashboard select `P-HYBRID` and configure a DO minimum of 4.0 mg/L for this software demonstration. Set pH and temperature thresholds independently for the controlled bench measurements. These are demonstration settings, not production guidance.

Load the replay credential into the current PowerShell session without displaying it. If the JSON mapping is on a single unquoted line in `.env`:

```powershell
$mappingLine = Get-Content .env | Where-Object { $_ -match '^NITRA_SIMULATION_API_KEYS_JSON=' } | Select-Object -First 1
$env:NITRA_DO_REPLAY_API_KEY = (($mappingLine -split '=',2)[1] | ConvertFrom-Json).'SIM-DO-001'
Remove-Variable mappingLine
```

If your `.env` uses quoting or another format, enter the matching value locally instead. Do not use the physical device secret. The publisher targets localhost only and uses the fixed pond and source identity.

## Replay operation

For a presentation (roughly three minutes):

```powershell
python -m iot.simulator.replay_do --send --interval-seconds 5
```

For a regular-cadence demonstration (roughly three hours):

```powershell
python -m iot.simulator.replay_do --send --interval-seconds 300
```

Use only one publisher at a time. Each record is stamped with the actual replay time in UTC, not a fabricated historical capture time. Accelerated replay is not a five-minute time series for AI. Do not combine histories with different cadences when evaluating preflight. A delivery error stops the publisher; it does not retry potentially accepted records or automatically restart. Ctrl+C stops replay, leaving already stored readings intact.

```powershell
Remove-Item Env:NITRA_DO_REPLAY_API_KEY
```

The existing API returns `201` and `validationStatus`; verify stored history and source metadata as well. The dedicated pond rejects other sources/parameters, retains no registered aerator and suppresses operational DO recommendations. Its alert type `actual` identifies the threshold engine (as opposed to predictive alerts), not the physical provenance: `sourceReference.sourceType=simulation` identifies these events. The dashboard labels this pond as demonstration-only. AI forecasting remains subject to the existing research and deployment checks. Do not run the legacy multi-parameter simulator against this pond.

## Verification

```powershell
python -m unittest discover -s iot/simulator/tests -p 'test_replay_do.py' -v
```

See [verification and evidence](../esp32/physical/TESTING.md) for demonstration scenarios and hardware acceptance records. Results are only recorded after executing the respective test.

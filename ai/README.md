# Nitrá AI

Nitrá separates an integrated synthetic demonstration, an IoT integration environment and offline research on historical aquaculture datasets. Forecasting models are evaluated within their respective data domains. The application demonstration is restricted to synthetic trajectories rather than field-validated inference.

## Choose a guide

| Goal | Guide |
|---|---|
| Train models, seed a pond and demonstrate the full application | [Software demonstration](demo/README.md) |
| Reproduce historical dataset experiments and quality audits | [Research methodology and commands](forecasting/README.md) |
| Understand historical performance, limitations and deployment decisions | [Research results](forecasting/RESULTS.md) |
| Record automated and manual verification evidence | [Test documentation](../docs/test-cases/README.md) |
| Set up IoT or physical sensors | [IoT guide](../iot/README.md) |

## Forecasting scope

| Parameter | P001 software demonstration | P-HYBRID hardware integration | Historical research |
|---|---|---|---|
| DO | Synthetic reading and trained forecast | Independent synthetic DO without hosted forecasting | Montería and Kaggle, unverified physical units |
| pH | Synthetic reading and trained forecast | Reserved for physical readings, outside application forecast scope | Historical regression and transfer |
| Temperature | Synthetic reading and trained forecast | Reserved for physical readings, outside application forecast scope | Historical regression and transfer |
| Salinity | Outside the demonstration forecast scope | Outside the measurement scope | Unavailable for the supplied datasets |

P001 uses `SIM-DEMO-001`. P-HYBRID reserves `SIM-DO-001` for synthetic DO and `SEN-HYBRID-001` for ESP32 pH and temperature. The separation allows repeatable model evaluation independently of sensor integration, which requires separate checks of calibration, timing and source provenance. The synthetic models estimate values 60 minutes after the latest observation using 12 consecutive five-minute inputs. DO predictive warnings, treatment tracking and software aeration form a human-authorized workflow. pH and temperature provide independent numerical forecasts and threshold assessments. Historical research artifacts remain offline. The local development DO worker retains a separate hybrid compatibility path, outside the hosted hybrid dashboard scope.

## Directory map

```text
ai/
├── README.md
├── demo/                  # Synthetic generators, training, inference, worker image and tests
│   ├── README.md          # Complete application demonstration
│   └── tests/
├── forecasting/           # Historical dataset loaders, model experiments, audits and tests
│   ├── README.md          # Research reproduction
│   ├── RESULTS.md         # Findings and interpretation
│   └── tests/
├── shadow_inference.py    # Read-only research compatibility and historical replay
├── data/                  # Source manifest and local datasets
├── artifacts/             # Local generated data, reports and model files
├── requirements.txt
└── Dockerfile.research
```

`data/` and `artifacts/` remain local and ignored by Git except their placeholders and `data/source-manifest.csv`. The manifest contains source metadata rather than measurements. Raw datasets, training trajectories, joblib files, research outputs and credentials remain local. The three validated JSON exports in `backend/app/demo_models/` are the explicit deployment asset exception. See the [data sourcing guide](../docs/data-sourcing.md) and [export procedure](demo/README.md#export-deployment-models).

## Shared environment

From the repository root in PowerShell with Docker Desktop running:

```powershell
docker build -f ai/Dockerfile.research -t nitra-ai-research:local .
$repo = (Get-Location).Path
```

The demo worker extends this local image with backend dependencies, preserving the training and inference library versions. A host Python 3.12 environment is also supported for offline experiments:

```powershell
python -m venv ai/.venv
.\ai\.venv\Scripts\Activate.ps1
python -m pip install -r ai/requirements.txt
python -m unittest discover -s ai/forecasting/tests -v
```

The historical experiment dependencies are also listed in `forecasting/requirements.txt`. See the [test guide](../docs/test-cases/ai-demonstration.md) for the complete model and backend verification commands.

## Integration boundaries

- Both the local development worker and hosted internal publisher use `backend/app/services/predictions.py::record_prediction()` after checking input provenance, cadence, units, freshness and model compatibility. Hosted inference uses learned tree structures exported to JSON and shared features in `backend/app/services/model_inference.py`. GET requests read stored results. Hosted access is an additional demonstration environment rather than a requirement for model evaluation.
- An unavailable prediction is not a safe condition. Parameters are evaluated separately. Historical `ready` quality status means only that input checks passed, not that deployment is approved.
- Research artifacts are `researchOnly: true` and `deploymentEligible: false`. Synthetic artifacts are `scope: synthetic_demonstration_only` and `deploymentEligible: false`. Neither is approved for real pond decisions.
- Forecasts never issue equipment commands. A human-authorized software acknowledgment is not verified physical operation. See the [integration contract](../docs/integration-contracts.md).
- Load joblib files only from trusted local training. Checksums detect corruption but do not make untrusted pickle files safe.

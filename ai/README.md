# Nitrá — AI (research-only)

Kode eksperimen dan evaluasi kualitas air berada di [`forecasting/`](forecasting/). Prediksi **DO, pH, dan temperatur** tersedia sebagai *artefak penelitian*, **bukan model produksi**. Prediksi salinitas masih `unavailable`. AI tidak otomatis mengaktifkan aerator atau mengubah endpoint FastAPI.

## Struktur yang digunakan

```text
ai/
├── README.md
├── requirements.txt
├── data/
│   ├── .gitkeep
│   └── source-manifest.csv
├── artifacts/
│   └── .gitkeep
└── forecasting/
    ├── README.md
    ├── normalize_monteria.py
    ├── experiment.py
    ├── export_research.py
    ├── inference.py
    ├── evaluate_warnings.py
    ├── early_warning_research.py
    ├── cross_pond_validation.py
    ├── data_quality.py
    └── tests/
```

`data/` menampung dataset asli/hasil normalisasi **lokal** dan `artifacts/` menampung JSON serta model `.joblib` **lokal**. Keduanya diabaikan Git, kecuali `.gitkeep` dan `data/source-manifest.csv`. Jangan commit data mentah, model, secrets, atau hasil evaluasi yang besar. `source-manifest.csv` berisi **metadata sumber**, bukan baris pengukuran; field yang belum terverifikasi sengaja dikosongkan.

## Setup dan pengujian

Jalankan dari root repository (PowerShell):

```powershell
python -m venv ai/.venv
.\ai\.venv\Scripts\Activate.ps1
python -m pip install -r ai/requirements.txt
python -m unittest discover -s ai/forecasting/tests -v
python -m ruff check ai/forecasting
```

Panduan semua perintah untuk normalisasi, training, inferensi, evaluasi warning, transfer antar-kolam, dan *data quality gate* ada di [`forecasting/README.md`](forecasting/README.md). Dependency khusus eksperimen juga tercatat di `forecasting/requirements.txt` untuk penggunaan terpisah.

## Data dan keputusan model

| Sumber | Dipakai untuk | Batasan utama |
|---|---|---|
| Montería Hourly Aquaculture (Mendeley) | Baseline 60 menit dan model regresi DO/pH/suhu | Timezone dan satuan sumber belum diverifikasi secara independen |
| Kaggle Sensor-Based Aquaponics, terutama Pond 3 dan 4 | Eksperimen 5-menit dan validasi transfer antar-kolam | Header DO `g/ml` belum cocok dengan unit backend; indikasi flatline dan domain shift |

Parameter dievaluasi **independen** dengan split kronologis, pembatasan kebocoran waktu, dan MAE/RMSE dibanding persistence. Input history tidak boleh mengandung nilai sesudah waktu prediksi; target dibentuk tepat 60 menit ke depan, tanpa interpolasi gap secara diam-diam.

## Batas integrasi

- `ready` dari *input quality gate* hanya menyatakan kelayakan **data input**, **bukan** izin deployment model.
- Seluruh artefak Montería/Kaggle saat ini `researchOnly: true` dan `deploymentEligible: false`.
- Input backend kelak memerlukan `pond_id`, `parameter_code`, histori bersumber jelas, unit kanonis, timestamp timezone-aware, dan identitas reading sumber yang valid/fresh. Pembacaan simulasi tidak boleh diklaim berasal dari sensor fisik.
- Penulisan prediksi operasional harus melalui service `backend/app/services/predictions.py::record_prediction()` setelah validasi dan otorisasi; **jangan** menulis langsung ke database dari eksperimen AI.
- Kontrak lintas tim: [`docs/integration-contracts.md`](../docs/integration-contracts.md). Kontrak HTTP yang berlaku tetap OpenAPI/backend.

## AI Shadow Inference & Model Compatibility

Runner `ai/shadow_inference.py` menilai kecocokan histori telemetry terhadap metadata model penelitian, **tanpa menulis ke backend**. Install dependency `ai/requirements.txt`; ambil token melalui prosedur login di [`iot/README.md`](../iot/README.md), lalu jalankan dari root repository:

```powershell
python -m ai.shadow_inference telemetry `
  --pond-id P001 --parameter DO --interval-minutes 5 `
  --expected-source-type simulation --expected-source-id SIM-001 `
  --model-dir ai/artifacts/forecasting/research-models `
  --output ai/artifacts/forecasting/shadow-telemetry-do.json
```

Mode `telemetry` hanya melakukan GET histori per parameter dengan `NITRA_MONITORING_TOKEN`. Ia membandingkan kualitas input, 6 histori, interval, schema fitur, checksum artefak, satuan, basis timestamp, dan domain model. **Tidak ada `.joblib` yang di-load atau angka prediksi live yang dibuat**. Model Montería hourly 60-menit dengan timestamp sumber tanpa offset **tidak cocok** dengan telemetry ber-offset UTC dan biasanya 5-menit. Laporan selalu `shadowPrediction=null`, `predictionStatus=unavailable`, dan `deploymentEligible=false`.

Eksperimen terpisah untuk **replay historis saja**, menggunakan CSV Montería byte-for-byte yang checksum-nya cocok dengan manifest hasil export lokal:

```powershell
python -m ai.shadow_inference replay `
  --input ai/data/monteria_hourly.csv `
  --model-dir ai/artifacts/forecasting/research-models `
  --parameter DO --as-of 2024-05-24T20:00:00 `
  --trusted-local-artifacts `
  --output ai/artifacts/forecasting/shadow-replay-do.json
```

`--trusted-local-artifacts` harus dipakai **hanya** untuk `.joblib` yang kamu hasilkan sendiri di lokal: pickle/joblib berbahaya jika berasal dari pihak tak tepercaya. Nilai `shadowPrediction.predictedValueSourceScale` pada replay bukan mg/L yang terverifikasi atau hasil prediksi API. Kedua mode tidak memicu predictive alert, menyimpan prediksi, atau mengendalikan aerator. Tes otomatis: `python -m unittest discover -s ai/forecasting/tests -v`.

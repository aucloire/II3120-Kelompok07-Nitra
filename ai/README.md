# Nitrá — AI

Modul ini menangani **data, training, evaluasi, dan artefak model**. Training tidak berjalan di endpoint GET dan tidak boleh mengubah 18 endpoint bisnis yang sudah ada.

## Mulai bekerja

Dari root repository, gunakan Python 3.12 pada lingkungan AI terpisah dari dependency backend:

```powershell
python -m venv ai/.venv
.\ai\.venv\Scripts\Activate.ps1
python -m pip install -r ai/requirements.txt
```

Pada Linux/macOS, aktivasi dengan `source ai/.venv/bin/activate`. File `.venv` tidak masuk Git.

## Tanggung jawab

1. **Data Engineering**: audit asal, lisensi, timestamp, identitas kolam, interval, kualitas data, unit, dan missing values. Isi `data/source-manifest.csv` sebelum eksperimen. Raw dataset tidak masuk Git.
2. **Model Development**: baseline persistence, fitur lag/rolling yang bebas kebocoran masa depan, split kronologis, serta MAE/RMSE pada test set terpisah.
3. Prediksi **DO, PH, TEMPERATURE, SALINITY** diputuskan kelayakannya *per parameter*, bukan dipaksa satu model atau satu dataset untuk semuanya.
4. Horizon target awal: **60 menit**. Jika resolusi/timestamp dataset tidak memungkinkan, dokumentasikan keterbatasan; jangan membentuk label 60 menit secara fiktif.
5. Tidak boleh mengaku ada hasil model sebelum pipeline dieksekusi dan metriknya dibuktikan.

## Kontrak handoff ke Lead Developer

Model handoff harus mencakup: `parameter_code`, `pond_id` atau konteks dataset, input history berurutan waktu, horizon dalam menit, nilai prediksi (atau status unavailable), waktu target, versi model, metadata fitur, serta evaluasi MAE/RMSE. Input inference **tidak boleh** mencakup nilai sesudah waktu prediksi.

Lead Developer menangani penyimpanan ke `backend/app/services/predictions.py::record_prediction(...)`, yang mensyaratkan reading sumber **valid, dari pond yang sama, dan masih fresh**. AI Developer **tidak** perlu membuat endpoint baru atau menulis langsung ke PostgreSQL.

Lihat `data/README.md`, `training/README.md`, `evaluation/README.md`, dan `artifacts/README.md`. Kontrak sinkronisasi lintas tim ada di `../docs/integration-contracts.md`.

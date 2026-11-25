# Nitrá — Forecasting & Data-Quality Research

**Status: offline research only.** Modul ini tidak menjalankan inferensi pada endpoint GET, tidak menyimpan prediksi ke PostgreSQL, tidak membuktikan akurasi lapangan, dan tidak menghasilkan kendali aerator otomatis. Horizon eksperimen: **60 menit**. Target: DO, PH, TEMPERATURE, SALINITY. Status masing-masing target dievaluasi independen; SALINITY tetap `unavailable` jika data bertimestamp tidak tersedia atau tidak cukup.

## Dataset dan dependency

- **Montería:** simpan `Monteria_Aquaculture_Data.xlsx` di `ai/data/`, normalisasi menjadi `monteria_hourly.csv` menggunakan sheet `Hourly Data`. Ada 4.345 pembacaan berinterval 60 menit; waktu dipertahankan sebagai *source-local*, bukan UTC terverifikasi. CSV dengan kolom tambahan `SALINITY` dapat diteliti jika pengukuran sebenarnya tersedia, tetapi normalisasi workbook bawaan **tidak mengarang kolom salinitas**.
- **Kaggle:** simpan ZIP asli sebagai `ai/data/kaggle-aquaponics.zip`, berisi `IoTPond3.csv` dan `IoTPond4.csv`. Header `Dissolved Oxygen(g/ml)` memiliki unit yang **belum terverifikasi**; nilai tidak boleh langsung diperlakukan sebagai mg/L. Label `CET`/`CEST` dipertahankan sebagai jam lokal, tanpa konversi UTC yang diklaim benar.
- Manifest sumber ada di `ai/data/source-manifest.csv`. Dataset dan hasil `.joblib`/JSON berada di folder lokal yang diabaikan Git.

Dari root repo, aktifkan Python 3.12+ dan install `python -m pip install -r ai/requirements.txt`. Jalankan tes `python -m unittest discover -s ai/forecasting/tests -v`.

## Jalankan eksperimen (PowerShell)

```powershell
# Normalisasi Excel asli dan uji baseline per dataset
python -m ai.forecasting.normalize_monteria `
  --input ai/data/Monteria_Aquaculture_Data.xlsx `
  --output ai/data/monteria_hourly.csv
python -m ai.forecasting.experiment --dataset monteria `
  --input ai/data/monteria_hourly.csv `
  --output ai/artifacts/forecasting/monteria.json
python -m ai.forecasting.experiment --dataset kaggle `
  --input ai/data/kaggle-aquaponics.zip --pond-file IoTPond3.csv `
  --output ai/artifacts/forecasting/kaggle_pond3.json

# Ekspor hanya model penelitian terpilih berdasarkan validation MAE
python -m ai.forecasting.export_research `
  --input ai/data/monteria_hourly.csv `
  --output-dir ai/artifacts/forecasting/research-models

# Replay historis: BUKAN prediksi sensor live
python -m ai.forecasting.inference `
  --input ai/data/monteria_hourly.csv `
  --model-dir ai/artifacts/forecasting/research-models `
  --parameter DO --as-of 2024-05-24T20:00:00

# Analisis warning pada skala sumber, bukan ambang biologis terverifikasi
python -m ai.forecasting.evaluate_warnings `
  --input ai/data/monteria_hourly.csv `
  --model-dir ai/artifacts/forecasting/research-models `
  --parameter DO --min 6 `
  --output ai/artifacts/forecasting/warnings-do6.json

# Penelitian deteksi risiko: calibration pada early validation,
# assessment pada late validation (bukan bukti independen)
python -m ai.forecasting.early_warning_research `
  --input ai/data/monteria_hourly.csv `
  --model-dir ai/artifacts/forecasting/research-models `
  --min 6 --output ai/artifacts/forecasting/risk-do6.json

# Pengujian lintas-kolam tanpa re-training memakai label target holdout
python -m ai.forecasting.cross_pond_validation `
  --input ai/data/kaggle-aquaponics.zip --min 4 `
  --output ai/artifacts/forecasting/cross-pond-do4.json

# Pemeriksaan kualitas input (independen dari CLI inference)
python -m ai.forecasting.data_quality `
  --dataset monteria --input ai/data/monteria_hourly.csv `
  --parameter DO --as-of 2024-05-24T20:00:00 `
  --output ai/artifacts/forecasting/quality-monteria-do.json
python -m ai.forecasting.data_quality `
  --dataset kaggle --input ai/data/kaggle-aquaponics.zip `
  --pond-file IoTPond3.csv --parameter DO `
  --as-of 2021-07-28T17:00:00 `
  --output ai/artifacts/forecasting/quality-pond3-flatline.json
```

Kegunaan dan argumen lebih lengkap: `python -m ai.forecasting.<nama_modul> --help`. Semua file keluaran diletakkan di `ai/artifacts/` dan tidak dikomit.

## Metodologi forecasting

- Setiap target memakai **enam pembacaan historis berurutan**, fitur lag, perubahan historis, mean/std dan fitur jam sin/cos. Nilai target tepat **60 menit sesudah origin**; tidak ada pengisian gap fiktif.
- Montería memakai observasi per jam. Kaggle memakai **median tiap bucket lima menit yang lengkap**. Untuk Pond 4, 47 baris berisi tanggal tanpa jam serta tanpa pembacaan sensor dikeluarkan; jam tidak direka.
- Batas penyaringan engineering (DO 0–40; PH 0–14; TEMPERATURE -5–60) **bukan** pembuktian kalibrasi ataupun batas aman budidaya.
- Split kronologis train 65%, validation 15%, test 20% dengan *boundary purging*. Pemilihan antara persistence dan Random Forest didasarkan pada **validation MAE**, tidak pada test.
- Random Forest awal memakai 80 pohon, kedalaman maksimum 12, minimum leaf 3, `random_state=42`. Laporan test menggunakan sampel yang setara antara baseline dan model.
- `.joblib` hanya boleh dimuat dari hasil ekspor lokal tepercaya. SHA-256 mendeteksi perubahan tak sengaja, tetapi **bukan** autentikasi file pickle.

### Ringkasan regresi Montería (868 test windows; MAE, skala data sumber)

| Parameter | Validation persistence | Validation RF | Test persistence | Test RF |
|---|---:|---:|---:|---:|
| DO | 0.7138 | 0.4996 | 0.7088 | 0.4994 |
| PH | 0.2427 | 0.1690 | 0.2355 | 0.1675 |
| TEMPERATURE | 0.7154 | 0.5100 | 0.7031 | 0.4898 |

Train/validation/test windows per parameter: **2.819/650/868**. RF lebih baik dibanding persistence pada ketiga parameter, tetapi satu dataset bukan validasi kolam independen. File sumber Montería ternormalisasi yang direproduksi memiliki SHA-256 `320c64d9d8b01e278c18b29e8cc4b1e812bf02aceab7691fab864a450640d268` (hash berubah jika isi file berubah). Versi dan checksum tiap artefak dicatat di `manifest.json` hasil `export_research`.

## Validasi peringatan prediktif

Threshold di bawah adalah **skenario angka pada skala sumber**, bukan batas aman biologis yang berlaku umum. Peringatan mengikuti ketaksamaan ketat (`< min` atau `> max`). Jika tak ada kejadian positif, recall/precision dapat `null` dan tidak boleh dilaporkan sebagai 100%.

| Skenario pada test Montería | Target abnormal | Persistence terdeteksi | RF regresi terdeteksi |
|---|---:|---:|---:|
| DO < 4.0 | 0 | 0 | 0 |
| DO < 6.0 (sensitivitas post-hoc) | 57 | 3 | 0 |
| PH di luar 6.5–8.5 | 1 | 0 | 0 |
| TEMPERATURE di luar 24–32 | 0 | 0 | 0 |

Regresi dengan MAE kecil **tidak membuktikan deteksi warning**. Pada DO < 6, RF regresi melewatkan 57/57 target warning. Threshold DO 6 diperiksa setelah melihat distribusi test, sehingga tidak boleh menjadi klaim konfirmatori.

### Penelitian klasifikasi risiko DO

Dengan skenario DO < 6, data training mengandung 199 target positif. Validation awal (*calibration*) mengandung 21 dan validation akhir (*assessment*) 24. Kandidat dipilih hanya pada calibration: balanced logistic regression vs balanced Random Forest; cutoff memakai kuota maksimal 10% warning pada calibration. RF risiko terpilih menghasilkan **TP=4, FP=22, FN=20, TN=279** di late-validation (precision 15,4%, recall 16,7%). Baseline persistence pada bagian yang sama menghasilkan TP=1, FP=23, FN=23. Hasil tetap **eksploratif** karena threshold pernah diperiksa pada test lain; model **tidak siap untuk peringatan operasional**. Tidak ada model risiko dilatih untuk DO < 4 karena contoh warning training tidak cukup.

## Validasi transfer antar-kolam Kaggle

Model hanya dilatih pada kolam sumber dan dipilih memakai validation kolam sumber; kemudian kedua model diuji pada test kolam tujuan. Tidak ada penyesuaian dari label test kolam tujuan. Hasil (MAE skala sumber):

| Transfer | Target | Persistence | RF |
|---|---|---:|---:|
| Pond 3 → 4 | DO | **1.8573** | 2.3887 |
| Pond 3 → 4 | PH | **0.0154** | 0.1261 |
| Pond 3 → 4 | TEMPERATURE | 0.0792 | **0.0619** |
| Pond 4 → 3 | DO | **0.1465** | 0.7649 |
| Pond 4 → 3 | PH | **0.0707** | 0.6836 |
| Pond 4 → 3 | TEMPERATURE | **0.0679** | 0.2566 |

Pada skenario DO < 4, recall persistence Pond 3→4 sekitar 76,7%, tetapi Pond 4→3 hanya 5,5%; klasifikasi risiko Pond 4→3 gagal mendeteksi 109 target abnormal. Ini menunjukkan pergeseran distribusi yang besar, **bukan** generalisasi AI yang terbukti. Pada Pond 3, pemeriksaan menemukan sekitar **25,1% bucket DO dalam rentetan flatline panjang** dan nilai `5.08` muncul sangat sering. Baris yang tetap konstan tidak otomatis berarti sensor rusak, tetapi tidak boleh dianggap bukti kualitas prediksi tinggi.

## Data Quality & Readiness Gate

`data_quality.py` mengaudit kelengkapan enam input historis, urutan/interval timestamp, freshness, rentang engineering, lonjakan, *flatline*, riwayat konteks, satuan, dan basis waktu. Keputusan:

- `ready`: pemeriksaan **input** lolos; **bukan** kelayakan model untuk deployment.
- `degraded`: provenance belum lengkap atau indikasi anomali; perlu investigasi.
- `unavailable`: histori wajib hilang, timestamp invalid/stale, atau nilai tidak bisa dipercaya untuk membuat input.

Pada contoh Montería 2024-05-24 20:00 DO, status `degraded` karena `UNIT_UNVERIFIED` dan `TIME_BASIS_UNVERIFIED`, tanpa flatline/spike pada konteks terpilih. Pada contoh Kaggle Pond 3 2021-07-28 17:00, `degraded` juga memuat `SUSPECTED_FLATLINE` (255 menit) serta `SUSPECTED_SPIKE` (7). *Preflight* ini **belum otomatis dipanggil oleh CLI inference lama**; integrasi resmi harus membutuhkan kesiapan data **dan** validasi model secara terpisah.

## Pengambilan keputusan

**Jangan aktifkan model atau predictive warnings pada FastAPI.** Perlu verifikasi satuan/timezone/kondisi sensor, data yang benar-benar independen, evaluasi episode warning, dan kontrak history backend yang cocok. Model Montería dilatih pada **interval satu jam** dan tidak boleh langsung diberi histori simulator lima-menit. DO di Kaggle tidak boleh diklaim mg/L tanpa validasi sumber. Salinitas masih `unavailable`.

Pembacaan aktual, penilaian threshold aktual, dan rekomendasi manual backend tetap dapat berjalan terpisah dari AI. Angka di atas adalah hasil eksperimen yang pernah dijalankan dan direproduksi pada sumber tertentu, **bukan jaminan akurasi sensor lapangan atau produksi**.

## DO model improvement benchmark (research-only)

`do_model_improvement.py` membandingkan persistence, tren teredam, Ridge, dan Random
Forest untuk prediksi DO **60 menit ke depan**. Seluruh kandidat memakai baris
input/target yang sama: enam pembacaan berurutan DO, pH, dan temperatur tanpa
interpolasi. Kandidat ML diuji dengan fitur DO saja atau tambahan pH+suhu.
Pemilihan hanya memakai *validation* kronologis dengan *purge* di batas split;
kandidat harus lebih baik **setidaknya 5%** dari persistence pada MAE validasi,
atau sistem memilih persistence. *Test* dan kolam tujuan tidak dipakai untuk
memilih maupun melatih kandidat. Cutoff DO rendah, jika diberikan, adalah
**skenario source-scale eksploratif**, bukan ambang keselamatan biologis.

Dari root repo (PowerShell), gunakan dataset lokal yang sudah disiapkan:

```powershell
python -m ai.forecasting.do_model_improvement `
  --dataset monteria --input ai/data/monteria_hourly.csv `
  --low-do-cutoff 4 --export-research-model `
  --output ai/artifacts/forecasting/do-improvement-monteria.json

python -m ai.forecasting.do_model_improvement `
  --dataset kaggle --input ai/data/kaggle-aquaponics.zip `
  --pond-file IoTPond3.csv --target-pond-file IoTPond4.csv `
  --low-do-cutoff 4 `
  --output ai/artifacts/forecasting/do-improvement-pond3-to-4.json

python -m ai.forecasting.do_model_improvement `
  --dataset kaggle --input ai/data/kaggle-aquaponics.zip `
  --pond-file IoTPond4.csv --target-pond-file IoTPond3.csv `
  --low-do-cutoff 4 `
  --output ai/artifacts/forecasting/do-improvement-pond4-to-3.json

python -m unittest discover -s ai/forecasting/tests -v
```

`--export-research-model` opsional: hanya menyimpan model kandidat ML yang
terpilih beserta checksum dan manifest research-only; bila persistence terpilih,
tidak ada model ML yang diekspor. **Artefak ini tidak kompatibel otomatis
sebagai model produksi maupun pengganti `inference.py`/shadow replay lama.**
Jangan memuat `.joblib` dari sumber tidak tepercaya. Laporan mencatat MAE/RMSE,
skenario DO rendah, transfer antar-kolam, dan indikasi flatline, semuanya pada
**skala dataset asal**. Satuan dan zona waktu Kaggle/Montería, kalibrasi probe,
dan validasi kolam Nitrá tetap belum terverifikasi: `deploymentEligible=false`,
`predictionStatus=unavailable`, dan tidak ada perintah aerator otomatis.

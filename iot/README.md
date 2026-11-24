# Nitrá — IoT

Sumber pembacaan Nitrá dibedakan secara eksplisit: **simulasi** (`sourceType=simulation`) bukan bukti sensor fisik (`sourceType=iot`). Saat ini simulator HTTP Python dapat mengirim data sintetis ke backend development; firmware ESP32 masih merupakan rencana terpisah.

## Quick start simulator

Dari root repo, siapkan backend dan demo pond:

```powershell
docker compose up -d db backend
docker compose exec backend alembic upgrade head
docker compose exec backend python -m app.scripts.seed_demo
python -m pip install -r iot/simulator/requirements.txt
python -m iot.simulator.send_readings --dry-run
```

Ikuti [`simulator/README.md`](simulator/README.md) untuk menyetel kredensial secara lokal, mengirim batch, memeriksa hasil, dan menjalankan tes. Contoh payload ada di [`simulator/example_reading.json`](simulator/example_reading.json).

**Kontrak:** `POST /api/v1/ponds/{pondId}/readings`, `X-Device-Key`, `recordedAt` dengan offset timezone, unit per parameter (`DO=mg/L`, `PH=null`, `TEMPERATURE=°C`, `SALINITY=ppt`). Respons HTTP `201` tidak otomatis berarti pembacaan valid: periksa `validationStatus`. Endpoint monitoring dapat dibaca dengan Bearer operator/manager, bukan kunci simulator.

Untuk ESP32 fisik, lihat [`esp32/README.md`](esp32/README.md). Kontrak integrasi antarmodul ada di [`../docs/integration-contracts.md`](../docs/integration-contracts.md). Tidak ada prediksi AI maupun kontrol aerator otomatis dalam simulator ini.

## Telemetry quality preflight (read-only)

Setelah simulator mengirim pembacaan ke backend, jalankan preflight untuk mengaudit
**riwayat yang benar-benar tersimpan**, bukan hanya respons POST. Pemeriksaan ini
membaca endpoint `GET /api/v1/ponds/{pondId}/readings` per parameter, memakai
Bearer token operator/manager. `X-Device-Key` **tidak** dapat membaca histori.
Tidak ada panggilan POST, pelatihan model, atau prediksi yang disimpan.

Buat token login dari kredensial lokal secara interaktif, tanpa memasukkan password
atau Bearer token ke argumen CLI:

```powershell
$username = Read-Host 'Username operator/manager'
$securePassword = Read-Host 'Password' -AsSecureString
$password = [System.Net.NetworkCredential]::new('', $securePassword).Password
$body = @{username = $username; password = $password} | ConvertTo-Json
$env:NITRA_MONITORING_TOKEN = (Invoke-RestMethod `
  -Uri 'http://localhost:8002/api/v1/auth/login' `
  -Method Post -ContentType 'application/json' -Body $body).accessToken
Remove-Variable password, body, securePassword
```

Audit DO dengan interval sensor yang **benar-benar digunakan** (5 menit pada contoh
ini) setelah terkumpul cukup riwayat; tiga pembacaan simulator berjarak dua detik
**tidak cukup** untuk lolos pemeriksaan:

```powershell
python -m iot.telemetry_preflight `
  --pond-id P001 `
  --parameter DO `
  --interval-minutes 5 `
  --output ai/artifacts/forecasting/iot-preflight-do.json

# Jika perangkat memang mengirim per jam:
python -m iot.telemetry_preflight --pond-id P001 --parameter ALL `
  --interval-minutes 60 --max-age-minutes 75 `
  --output ai/artifacts/forecasting/iot-preflight-hourly.json

Remove-Item Env:NITRA_MONITORING_TOKEN
```

`--parameter ALL` memeriksa DO, pH, temperatur, dan salinitas secara terpisah;
`--interval-minutes` mendukung 5 atau 60 dan toleransi default ±60 detik.
Preflight memakai maksimal 100 pembacaan terbaru **per parameter** (batas API),
memerlukan enam pembacaan berurutan dan konteks hingga tiga jam (atau lebih untuk
cadence hourly). Tidak ada interpolasi atau pengisian gap.

`inputStatus=unavailable` untuk input hilang, stale, invalid, duplikat, salah
unit, atau cadence yang tidak konsisten. `inputStatus=degraded` untuk indikasi
flatline/spike, konteks kurang lengkap, simulasi/manual, atau provenance tidak
terverifikasi. Batas spike/range adalah **heuristik rekayasa**, bukan batas aman
biologis. Unit pada payload hanya diverifikasi cocok dengan kontrak API, **bukan**
bukti kalibrasi fisik sensor.

**Kontrak provenance:** histori monitoring sekarang mengembalikan `deviceId`
(untuk `sourceType=iot`) atau `sourceIdentifier` (untuk `simulation`/`manual`)
pada setiap baris. Preflight menolak identitas yang tercampur di dalam satu
riwayat parameter, walaupun `sourceType`-nya sama. Kamu dapat membatasi identitas
sumber yang diharapkan:

```powershell
# Riwayat dari simulator (bukan sensor fisik):
python -m iot.telemetry_preflight `
  --pond-id P001 --parameter DO --interval-minutes 5 `
  --expected-source-type simulation --expected-source-id SIM-001 `
  --output ai/artifacts/forecasting/iot-preflight-sim001.json

# Hanya ketika memang ada perangkat IoT terdaftar yang mengirim data:
python -m iot.telemetry_preflight `
  --pond-id P001 --parameter DO --interval-minutes 5 `
  --expected-source-type iot --expected-source-id SEN-001
```

`ready` berarti **struktur dan kualitas input yang diperiksa lolos**, bukan
klaim sensor terkalibrasi ataupun model siap digunakan. Bila backend masih memakai
kontrak lama yang belum mengembalikan ID, preflight menandai
`SOURCE_IDENTITY_UNAVAILABLE` dan tetap `degraded`. Identitas yang tercatat oleh
API tidak membuktikan sensor fisik/kalibrasi, sehingga `sourceIdentityVerified=false`,
`deploymentEligible=false`, dan `predictionStatus=unavailable` tetap berlaku.
Model Random Forest Montería masih research-only dan belum kompatibel untuk
inferensi live lima menit. Laporan JSON di `ai/artifacts/` diabaikan Git.

Tes offline tanpa backend atau kredensial:

```powershell
python -m unittest discover -s iot/simulator/tests -v
python -m unittest discover -s iot/tests -v
```

## End-to-end integration (disposable PostgreSQL database)

Test ini menjalankan simulator → HTTP FastAPI → PostgreSQL → GET history →
preflight, tanpa memakai kolam atau data demo. Runner membuat database test
`nitra_iot_e2e_<random>`, menerapkan Alembic, menjalankan HTTP lokal dalam
container, lalu menghapus hanya database sementara tersebut. Membutuhkan
Docker Compose dan `.env` development; jangan jalankan pada server produksi.

```powershell
docker compose -f docker-compose.yml -f iot/e2e/compose.e2e.yml run --build --rm backend-iot-e2e
```

Tes mencakup normal, invalid (201 tetapi status `invalid`), partial, identitas
sumber tercampur, stale, penolakan autentikasi/unit, serta timeout tanpa retry
POST. Seluruh hasil harus mempertahankan `predictionStatus=unavailable` dan
`deploymentEligible=false`; tidak ada penyimpanan prediksi atau perintah aerator.
Tidak perlu token operator lokal: pengguna test dibuat hanya di database sementara.

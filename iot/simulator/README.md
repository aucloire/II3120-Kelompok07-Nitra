# Nitrá — HTTP Telemetry Simulator

Simulator **development-only** ini menghasilkan data air sintetis dan memanggil endpoint backend yang sudah ada. Ini **bukan** pembacaan perangkat IoT fisik, **bukan** inferensi AI, dan tidak mengirim perintah aerator. Backend menolak sumber `simulation` di luar `APP_ENV=development`.

## Menjalankan dari root repo (PowerShell)

Pastikan `.env` berisi `APP_ENV=development` dan `NITRA_INGEST_API_KEY` acak sepanjang setidaknya 16 karakter (jangan gunakan placeholder dari `.env.example`):

```powershell
docker compose up -d db backend
docker compose exec backend alembic upgrade head
docker compose exec backend python -m app.scripts.seed_demo
python -m pip install -r iot/simulator/requirements.txt

# Tampilkan payload contoh tanpa API key dan tanpa koneksi jaringan.
python -m iot.simulator.send_readings --dry-run

# Ambil key yang sudah terpasang di .env, tanpa mencetaknya ke terminal.
$env:NITRA_SIMULATION_API_KEY = ((Get-Content .env | Where-Object { $_ -like 'NITRA_INGEST_API_KEY=*' } | Select-Object -First 1) -split '=', 2)[1]

# Kirim tiga pembacaan sintetis, setiap dua detik.
python -m iot.simulator.send_readings --mode normal --count 3 --interval-seconds 2
```

`NITRA_SIMULATION_API_KEY` **hanya ada di environment proses pengirim**, bukan nama konfigurasi backend. Backend menggunakan `NITRA_INGEST_API_KEY` untuk development jika `NITRA_SIMULATION_API_KEYS_JSON` kosong. Jika mapping JSON per-source diaktifkan, isi environment pengirim dengan key untuk `SIM-001` yang cocok; fallback umum tidak dipakai. Jangan memasukkan secret ke argumen CLI, Git, atau screenshot. Sesudah pengujian, jalankan `Remove-Item Env:NITRA_SIMULATION_API_KEY`.

## Mode pengiriman

| `--mode` | Data sintetis | Ekspektasi respons |
|---|---|---|
| `normal` (default) | DO, pH, suhu, salinitas bervariasi ringan | HTTP 201, `validationStatus=valid` |
| `low_do` | DO rendah (~2 pada skala mg/L), parameter lain normal | 201, `valid`; **warning aktual bergantung konfigurasi threshold kolam** |
| `partial` | Hanya DO dan pH | 201, `valid` |
| `invalid` | DO `-1` (di luar engineering range backend) | 201, `invalid` — sengaja untuk uji validasi |

Contoh mode uji:

```powershell
python -m iot.simulator.send_readings --mode partial
python -m iot.simulator.send_readings --mode invalid
python -m iot.simulator.send_readings --mode low_do
python -m iot.simulator.send_readings --base-url http://localhost:8002 --pond-id P001 --source-id SIM-001 --count 5 --interval-seconds 60
```

Timestamp `recordedAt` dihasilkan setiap batch menggunakan waktu UTC dengan offset, bukan memakai timestamp statis di `example_reading.json`. Simulator selalu menulis `sourceType=simulation` dan `sourceIdentifier` (tidak pernah `deviceId`). Pembuatan data hanyalah variasi sintetis deterministik, bukan estimasi sensor atau model kualitas air.

## Kegagalan, duplikasi, dan verifikasi

- `401` berarti autentikasi ditolak; periksa key di kedua sisi. `404` berarti kolam belum tersedia. `409` berarti kolam nonaktif. `422` berarti payload/kontrak tidak sesuai. `503` perlu ditangani sebagai kegagalan, bukan sukses.
- Hanya kegagalan **pembentukan koneksi** yang di-retry terbatas (`--connect-retries`, default 2). Jika terjadi *read/write timeout* setelah POST mungkin dikirim, atau menerima respons non-201, simulator **tidak mengulang POST otomatis**, karena endpoint belum memiliki idempotency key. Periksa histori sebelum mengirim ulang manual.
- Periksa `readingId` dan `validationStatus` pada output. Mode `invalid` memang dapat tersimpan sebagai reading invalid; jangan menafsirkan status HTTP 201 sebagai data aman.
- Untuk memeriksa latest/history, gunakan dashboard atau `GET /api/v1/ponds/P001/readings/latest` dengan `Authorization: Bearer <token operator/manager>`. `X-Device-Key` tidak memberi akses membaca histori.
- Membuat alarm berbasis pembacaan `low_do` pada kolam demo **bukan** bukti sensor fisik mendeteksi kondisi air berbahaya.

## Tes

```powershell
python -m unittest discover -s iot/simulator/tests -v
python -m iot.simulator.send_readings --help
```

Tes memakai `httpx.MockTransport`, sehingga tidak mengirim data ke backend. Folder `iot/esp32` tetap terpisah hingga perangkat dan sensor sungguhan tersedia.

## Audit pembacaan tersimpan

Setelah mengirim simulasi, jalankan `python -m iot.telemetry_preflight`
untuk memeriksa histori melalui Bearer operator. Petunjuk login, contoh perintah,
dan keterbatasan provenance ada di [`../README.md`](../README.md).
Tiga POST sintetis berjarak dua detik tidak memenuhi cadence lima menit;
status `unavailable` dalam kondisi itu adalah hasil pengamanan yang benar.

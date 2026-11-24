# Nitrá — Simulator HTTP

Pemilik: IoT Developer. Implementasikan pengirim periodik berbasis Python; skeleton ini **belum** berisi simulator runnable.

## Input dan otorisasi

- Target: `POST http://localhost:8002/api/v1/ponds/P001/readings`.
- Payload mengacu pada `example_reading.json` dan memakai `sourceType=simulation`, `sourceIdentifier=SIM-001`.
- Header: `X-Device-Key: <secret development>` dan `Content-Type: application/json`.
- Dalam development, backend menerima `NITRA_INGEST_API_KEY` bila mapping sumber belum diatur. Untuk key per sumber, set `NITRA_SIMULATION_API_KEYS_JSON` sebagai mapping JSON dari `SIM-001` ke secret; tidak dimasukkan ke Git.
- `recordedAt` harus dibangkitkan pada waktu pengukuran dengan timezone; timestamp statis pada file contoh **bukan** timestamp untuk dikirim berulang kali.
- Format `measurements`: 1–4 parameter unik dari DO (mg/L), PH (`null`), TEMPERATURE (°C), SALINITY (ppt).

## Perilaku minimal yang harus dikembangkan

1. Host/port, pond ID, source ID, interval, dan key via argumen atau env lokal.
2. Modus `normal`, `warning`, `partial`, `invalid` dan `network_failure` untuk tes; nilai simulasi selalu diberi label simulasi.
3. Penanganan timeout, respons 401/404/422, retry terbatas dengan backoff, dan logging aman tanpa mencetak API key.
4. Bukti request POST `201` serta GET latest/history melalui akun operator (bukan key simulator).
5. Test otomatis untuk payload, timestamp, unit pH, data parsial dan error HTTP.

Jalankan dependency simulator dengan `python -m pip install -r iot/simulator/requirements.txt` dari root dalam virtualenv terpisah. Jangan mengklaim sensor fisik bekerja hanya karena simulator berhasil.

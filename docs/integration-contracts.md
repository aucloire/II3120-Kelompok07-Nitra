# Nitrá — Kontrak Integrasi Tim

Referensi utama untuk endpoint dan struktur data tetap **backend FastAPI/OpenAPI** serta kontrak bisnis pada `docs/api-contract/README.md`. Dokumen ini hanya panduan handoff antaranggota, bukan izin mengubah endpoint.

## AI → Backend (Lead Developer)

- Keempat parameter: `DO`, `PH`, `TEMPERATURE`, `SALINITY` dengan satuan `mg/L`, tanpa unit, `°C`, `ppt`.
- Handoff mencakup source manifest/lisensi, script preprocessing, training dan evaluasi kronologis, MAE/RMSE dibanding baseline, model artifact + checksum + model version, horizon dan kontrak input feature.
- Inference input hanya riwayat valid sampai waktu prediksi; jika model/data tak layak maka **unavailable** per parameter.
- Lead menghubungkan inference ke `record_prediction()` pada backend, dengan `pond_id`, parameter, value, generated/target timestamps timezone-aware, horizon, model_version, `source_reading_id` valid dan fresh. Model tidak perlu akses langsung ke database produksi.
- Output API bagi frontend: `GET /api/v1/ponds/{pondId}/predictions/latest` menampilkan null/unavailable saat tidak ada prediksi yang layak.

## IoT → Backend

- Endpoint: `POST /api/v1/ponds/{pondId}/readings`, `Content-Type: application/json`, `X-Device-Key`.
- `simulation` memerlukan `sourceIdentifier`, sementara `iot` memerlukan `deviceId` terdaftar; keduanya tidak boleh dipertukarkan.
- `recordedAt` berisi timestamp asli zona waktu, `measurements` 1–4 parameter unik dengan unit tepat. Contoh pada `iot/simulator/example_reading.json` adalah angka sintetis dan timestamp statis **hanya demonstrasi schema**.
- Respons sukses POST adalah `201`, berisi `readingId`, `receivedAt`, `validationStatus`. Respons 201 dengan `validationStatus=invalid` bukan tanda data aman.
- Kegagalan request harus dilaporkan, bukan diam-diam dianggap terkirim. Jangan mencetak key di log.

## Frontend → Backend

- Login `POST /api/v1/auth/login`, gunakan `Authorization: Bearer ...`; jangan memasukkan shared manager/device key maupun JWT secret ke JavaScript/Vite.
- Konsumsi endpoint bisnis yang ada; role manager/operator menentukan fungsi edit dan kontrol. Tampilkan loading, error, missing/stale dan prediksi unavailable secara eksplisit.
- Perintah aerator `202 queued` **bukan** status fisik motor menyala.
- Base URL lokal default `http://localhost:8002/api/v1`, bukan URL controller langsung.

## Quality Assurance → Seluruh tim

- Catat test ID, source commit, environment, input, expected/actual, status, dan bukti.
- Pisahkan uji simulator, uji sensor fisik, evaluasi model, acceptance backend, dan dashboard end-to-end.
- Tidak ada klaim AI akurat, data fisik, atau aerator sukses tanpa bukti aktual.

## Aturan integrasi

Setiap anggota bekerja di branch fitur, menulis atau memperbarui tes pada modulnya, melampirkan hasil pengujian dalam PR, dan meminta Lead Developer review sebelum merge ke `main`. Hindari mengubah file backend, database migration, dan kontrak API tanpa koordinasi.

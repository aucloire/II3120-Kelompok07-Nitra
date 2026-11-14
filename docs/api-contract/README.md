# Kontrak API Nitrá — D2 BAB 3.3

**Source of truth** adalah laporan Deliverable 2 final, BAB 3.3, khususnya tabel 3.1–3.9 dan contoh 3.3.5. Implementasi tidak boleh diam-diam mengubah semantik kontrak tersebut.

## Status implementasi

- Seluruh **18 endpoint bisnis** `/api/v1/ponds...` sudah terdaftar pada backend Nitrá.
- Dua endpoint tambahan `/api/v1/auth/login` dan `/api/v1/auth/me` digunakan untuk autentikasi, bukan bagian dari 18 endpoint bisnis D2.
- `/health` dan `/ready` adalah endpoint teknis.
- Dokumentasi OpenAPI otomatis tersedia pada `/openapi.json` dan Swagger `/docs` saat `APP_ENV=development`. Gunakan keduanya untuk melihat skema aktual; bandingkan dengan D2 bila ada perubahan.

## Aturan kontrak yang wajib dipertahankan

- `POST /api/v1/ponds/{pondId}/readings`: `sourceType`, `recordedAt`, `measurements[]`, serta `deviceId` untuk IoT atau `sourceIdentifier` untuk simulasi/manual sesuai skema.
- `GET /api/v1/ponds/{pondId}/readings/latest`: membedakan validitas, freshness, assessment aktual, dan nilai yang tidak tersedia.
- `GET /api/v1/ponds/{pondId}/predictions/latest`: hasil dan readiness setiap DO, PH, TEMPERATURE, SALINITY independen. Tanpa prediksi valid, nilai tetap `null` dengan status `unavailable`.
- `POST /api/v1/ponds/{pondId}/aerators/{aeratorId}/commands`: `202 Accepted` dan status `queued` bukan konfirmasi gerak aerator.
- Pembacaan `iot`, `simulation`, dan `manual` harus mempertahankan provenance dan tidak boleh disamakan.
- Akses dibatasi menurut role dan identitas sumber. Lihat [`../security.md`](../security.md).

Pengujian kesesuaian jumlah method dan path menggunakan representasi OpenAPI (`/openapi.json`), bukan mengasumsikan semua objek internal FastAPI `app.routes` mempunyai atribut `.path`. Lihat [`../test-cases/acceptance-test-plan.md`](../test-cases/acceptance-test-plan.md).

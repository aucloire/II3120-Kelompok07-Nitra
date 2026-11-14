# Nitrá D3 — Architectural baseline

**Sumber perancangan**: Deliverable 2 final, terutama BAB 3.1–3.4. Implementasi ini tidak menggantikan BPMN, SOAML, atau kontrak D2.

## Arsitektur prototipe

- Deployment development: modular monolith berbasis FastAPI, PostgreSQL, React/Vite, serta ESP32 atau simulator yang terpisah.
- Tujuh layanan SOAML direalisasikan sebagai modul logis. Tidak harus berupa tujuh container atau microservice.
- Ada 18 endpoint bisnis pada prefix `/api/v1`, sesuai D2 BAB 3.3. Penilaian aktual disajikan bersama `GET /ponds/{pondId}/readings/latest`, bukan endpoint assessment terpisah.
- Endpoint teknis `/health`, `/ready`, `/api/v1/auth/login`, dan `/api/v1/auth/me` berada di luar 18 endpoint bisnis D2.
- Training AI direncanakan offline. Endpoint prediksi membaca hasil yang disimpan; `GET` tidak melatih model.
- Penilaian aktual dan peringatan tetap dapat berfungsi saat model AI tidak tersedia. Readiness dan freshness prediksi ditangani per parameter.
- Tidak ada keputusan otomatis untuk menyalakan aerator. `202 Accepted` hanya berarti command diantrekan, bukan motor menyala atau keadaan fisik diverifikasi.

## Status implementasi setelah M3D

| Komponen | Status | Batasan |
|---|---|---|
| Monitoring, threshold, alert aktual, rekomendasi, tindakan | Terimplementasi | Validasi dan pengujian integrasi backend sudah tersedia |
| Prediksi API dan persistence | Terimplementasi | Belum ada pipeline training/inference AI terintegrasi; tiap parameter dapat `unavailable` |
| Status perangkat dan konteks kolam | Terimplementasi | Tidak mengklaim heartbeat atau sensor fisik tanpa bukti |
| Aerator command, status, audit | Terimplementasi | Perintah `queued`/`expired`; konfirmasi controller fisik belum tersedia |
| Login, JWT, role manager/operator, audit | Terimplementasi untuk prototipe | Rate limiting, token revocation, TLS publik, dan izin per kolam belum tersedia |
| Unit/API/acceptance tests | Tersedia | Uji AI nyata, perangkat, UI, dan lapangan belum tercakup |
| Integrasi AI, IoT, dashboard | Belum terverifikasi end-to-end | Milestone setelah baseline backend |

Rincian keamanan: [`security.md`](security.md). Rencana pengujian: [`test-cases/acceptance-test-plan.md`](test-cases/acceptance-test-plan.md). API D2: [`api-contract/README.md`](api-contract/README.md).

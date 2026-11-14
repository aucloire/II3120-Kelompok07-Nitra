# Aturan Bukti Pengujian Nitrá

Setiap skenario perlu mencatat: ID, requirement, prasyarat, input, langkah, hasil yang diharapkan, hasil aktual, status, tanggal, penguji, dan lokasi bukti.

## Tahap backend

- Tes otomatis untuk unit, API, autentikasi, dan alur acceptance ada di `backend/tests/`.
- Uji acceptance cepat menggunakan SQLite terisolasi; penerimaan PostgreSQL menggunakan database sementara `nitra_acceptance_...` melalui `python -m app.scripts.run_acceptance`.
- `AC-07` memverifikasi 18 method/path bisnis D2 lewat OpenAPI. Kode pemeriksaan tidak boleh mengasumsikan setiap elemen `app.routes` memiliki `.path`.
- Simpan keluaran terminal dan bukti relevan pada `docs/evidence/`, dengan tanggal dan lingkungan eksekusi. Kelulusan di laptop dan di GitHub Actions adalah dua bukti berbeda.

## Tahap integrasi berikutnya

- Data invalid, hilang, dan stale harus tetap ditangani sebagai unavailable, bukan aman secara otomatis.
- Model AI wajib dievaluasi dengan split waktu, MAE/RMSE per parameter, horizon, dan baseline.
- IoT harus membedakan data sensor aktual dan simulasi.
- Aerator harus membedakan `queued`, acknowledgement controller, `executed`, dan tingkat kepastian kondisi fisik; belum ada bukti eksekusi fisik pada baseline backend.
- Dashboard dan pengujian end-to-end nyata baru dapat diklaim lulus setelah integrasi komponen terkait.

Matriks skenario: [`acceptance-test-plan.md`](acceptance-test-plan.md).

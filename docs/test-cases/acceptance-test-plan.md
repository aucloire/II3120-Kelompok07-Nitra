# Nitrá — Backend Acceptance Test Plan

## Tujuan

Memverifikasi integrasi REST API BAB 3.3 Deliverable 2 berdasarkan skenario operasional, tanpa mengklaim bahwa model AI maupun controller aerator fisik sudah terhubung.

## Prasyarat

- Authorization beserta migration `a3c01f6e2d94` telah diterapkan.
- PostgreSQL dan FastAPI container tersedia dalam development Compose.
- Pengujian otomatis memakai akun dan pembacaan **sintetis khusus tes**, bukan data lapangan.
- Jalur PostgreSQL membuat database baru bernama `nitra_acceptance_<acak>` melalui role Docker yang punya izin `CREATE DATABASE`, menjalankan Alembic, kemudian menghapus database tersebut.
- **Jangan** menggunakan database `nitra` untuk operasi reset/truncate acceptance test.

## Skenario dan bukti yang harus dicatat

| ID | Requirement D2 | Skenario dan input | Hasil yang diharapkan | Hasil aktual | Status | Bukti |
|---|---|---|---|---|---|
| AC-01 | TR-N08, TR-F01 | Login manager/operator, akses tanpa token, pembatasan role | 200 dengan Bearer valid, 401 tanpa token, 403 jika operator melakukan aksi manager | Lulus pada pytest lokal (laporan pengembang) | Lulus lokal; evidence tertunda | Belum diarsipkan |
| AC-02 | TR-F01–TR-F04, TR-F07, TR-N05 | DO 3,2 pada threshold minimal 4,0; lanjut DO 5,1 | Alert aktual aktif, rekomendasi recheck/evaluate_aeration, lalu alert resolved | Lulus pada pytest lokal (laporan pengembang) | Lulus lokal; evidence tertunda | Belum diarsipkan |
| AC-03 | TR-F08, TR-F12 (parsial), TR-N09 (parsial) | Buat tugas, update operator, command ON manager, recheck DO 5,0 | Audit tindakan, evaluasi improved, command queued/idempotent, fisik belum diverifikasi | Lulus pada pytest lokal (laporan pengembang) | Lulus lokal; evidence tertunda | Belum diarsipkan |
| AC-04 | TR-N01, TR-N05, TR-N07 | DO tidak masuk akal; pH stale; parameter lainnya hilang | Status unavailable; tidak mengirim alert aktual palsu | Lulus pada pytest lokal (laporan pengembang) | Lulus lokal; evidence tertunda | Belum diarsipkan |
| AC-05 | TR-F06, TR-N07 | Belum ada model/hasil prediksi untuk empat parameter | GET 200 dengan tiap predictionStatus unavailable, tanpa angka fiktif | Lulus pada pytest lokal (laporan pengembang) | Lulus lokal; evidence tertunda | Belum diarsipkan |
| AC-06 | TR-F09, TR-F11, TR-N03 | Data simulation vs iot; laporan manual aerator | Source terpisah; status controller unknown; data perangkat hanya dari iot | Lulus pada pytest lokal (laporan pengembang) | Lulus lokal; evidence tertunda | Belum diarsipkan |
| AC-07 | Kontrak BAB 3.3 | Inspeksi path/method melalui OpenAPI | Tepat 18 endpoint bisnis D2; endpoint auth tambahan tetap terpisah | Lulus pada pytest lokal (laporan pengembang) | Lulus lokal; evidence tertunda | Belum diarsipkan |
| AC-08 | Pengamanan pelaksanaan uji | Target database di luar lingkungan development Docker | Runner menolak target yang tidak aman tanpa mengubah database | Lulus pada pytest lokal (laporan pengembang) | Lulus lokal; evidence tertunda | Belum diarsipkan |

Nilai DO/threshold dan konteks pada pengujian ini adalah **ilustrasi teknis**, bukan rekomendasi biologis umum.

## Menjalankan tes

Tes acceptance cepat dengan SQLite terisolasi:

```powershell
docker compose exec backend pytest -q tests/test_acceptance_workflow.py
```

Tes integrasi PostgreSQL dengan database sementara dan migration sesungguhnya:

```powershell
docker compose exec backend python -m app.scripts.run_acceptance
```

Pemeriksaan seluruh backend:

```powershell
docker compose exec backend pytest -q
docker compose exec backend ruff check app tests
docker compose exec backend alembic current
```

## Status verifikasi terkini

Pengembang telah melaporkan bahwa keseluruhan tes backend lulus pada lingkungan Docker lokal setelah koreksi AC-07. **Log terminal, tanggal lengkap eksekusi, commit hash, dan hasil runner PostgreSQL perlu dilampirkan** sebelum matriks di atas ditandai lulus sebagai bukti pengujian Nitrá. Status tabel mencerminkan laporan kelulusan pytest lokal dari pengembang, **bukan** verifikasi independen atau bukti bahwa runner PostgreSQL/CI sudah lulus.

GitHub Actions menjalankan unit/API test, linting, serta pengujian migration/acceptance pada PostgreSQL sementara. Status workflow harus dilihat pada tab Actions setelah patch CI diterapkan dan didorong ke branch terkait; adanya YAML saja tidak membuktikan workflow lulus.

## Dokumentasi hasil pengujian

Isi kolom **Hasil aktual** dan **Status** setelah pengujian di laptop selesai. Simpan keluaran terminal, screenshot respons di Swagger, atau log hasil acceptance ke `docs/evidence/` sebagai bukti. Jangan memakai hasil tes SQLite untuk mengklaim konektivitas PostgreSQL, AI lapangan, atau keberhasilan aktivasi aerator fisik.

**Tidak tercakup:** akurasi model AI (TR-N02: MAE/RMSE), pembentukan alert prediktif yang nyata, pemrosesan konfirmasi controller aerator, hardware IoT, dan pengujian UI. Semuanya memerlukan implementasi/integrasi komponen terkait.

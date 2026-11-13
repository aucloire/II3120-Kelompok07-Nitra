# Kontribusi proyek Nitrá

## Aturan kerja
- Maintainer/lead developer memegang keputusan akhir perubahan arsitektur dan kontrak API.
- Contributors bekerja pada branch fitur, **bukan langsung ke `main`**.
- Penamaan branch yang disarankan: `feat/monitoring`, `feat/dashboard`, `feat/iot`, `feat/ai`, `fix/<isu>`, `docs/<topik>`.
- Tetapkan owner modul di issue, lalu tinjau perubahan bersama sebelum merge.
- Jangan menambah endpoint bisnis baru tanpa cocokkan BAB 3.3. Semua prefix API `/api/v1`.
- Nyatakan asal pembacaan `iot`, `manual`, atau `simulation` secara eksplisit; server harus memverifikasi klaim asal ketika autentikasi dikembangkan.
- Hasil prediksi tidak memicu perintah aerator; hanya pengelola berwenang dapat mengirimkan perintah.
- Status HTTP `202 Accepted` bukan bukti status fisik aerator.
- Jangan menuliskan hasil pengujian sebelum pengujian benar-benar dilakukan.

## Definition of Done
1. Ada requirement dan operasi D2 yang dipetakan.
2. Pengujian skenario normal dan gagal yang relevan.
3. API contract sinkron dengan D2 (atau perubahan tercatat lewat ADR).
4. README/dokumentasi pengoperasian diperbarui.
5. Tidak ada token, `.env`, data mentah besar, model hasil training, atau bukti sensitif yang masuk Git.

## Roles modul (usulan)
- Lead/DevOps: arsitektur, GitHub settings, Docker, database, backend integration, CI.
- UI: layout React dan state UI terhadap contract yang disediakan backend.
- IoT: interface `POST /ponds/{pondId}/readings`, timestamp/sumber data, status koneksi.
- AI: data audit, temporal validation, predictor per parameter dan metadata kelayakan.

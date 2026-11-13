# Nitrá D3 — Architectural baseline (proposal)

**Sumber**: laporan final D1/D2, terutama BAB 3.1–3.4. Ini bukan pengganti desain.

- Deployment: development modular monolith, satu FastAPI process, PostgreSQL, React, komponen ESP32/simulator terpisah.
- Logika bisnis 7 modul sesuai service SOAML. Satu layanan logis tidak berarti satu container.
- Prefix seluruh API bisnis: `/api/v1`. Tidak menambah endpoint assessment terpisah; `GET /readings/latest` memuat status penilaian.
- `/health` dan `/ready` adalah endpoint observabilitas development, **bukan** tambahan kontrak bisnis D2.
- Training AI offline; prediksi dan penilaian dapat dijalankan internal; dashboard hanya GET hasil tersimpan.
- Assessment aktual tidak bergantung pada kesiapan AI.
- Prediction readiness, sumber data, timestamp, dan kelayakan diukur per parameter.
- Tidak ada automated aerator decision. Backend accepted != physical actuation verified.

**Belum dilaksanakan**: models, migrations, 18 endpoint bisnis, autentikasi, background jobs, AI inference, konektivitas ESP32, kontrol perangkat. Scaffold hanya bukti bootstrapping lingkungan.

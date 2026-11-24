# Nitrá — IoT

Dua pilihan sumber: simulator Python (prioritas) dan ESP32 fisik (jika ada perangkat). **Simulator dan hardware bukan data yang sama**.

1. Jalankan backend lokal: `docker compose up -d db backend`.
2. Siapkan schema dan demo pond: `docker compose exec backend alembic upgrade head` lalu `docker compose exec backend python -m app.scripts.seed_demo`.
3. `P001` adalah pond demo; `SEN-001` device terdaftar (belum berarti sensor terhubung).
4. Simulator menggunakan `sourceType=simulation` dan `sourceIdentifier`, bukan `deviceId`.
5. Hardware sensor fisik menggunakan `sourceType=iot` dan `deviceId` yang terdaftar.
6. Semua request memakai `POST /api/v1/ponds/P001/readings` dan header `X-Device-Key` khusus sumber. Secret hanya di env lokal; jangan masuk Git, screenshot, atau firmware publik.
7. Verifikasi hasil dengan `GET /api/v1/ponds/P001/readings/latest` melalui Bearer token operator/manager. Data harus tetap menampilkan sumbernya.

Lihat `simulator/README.md`, `esp32/README.md`, dan `../docs/integration-contracts.md`.

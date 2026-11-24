# Nitrá — IoT

Sumber pembacaan Nitrá dibedakan secara eksplisit: **simulasi** (`sourceType=simulation`) bukan bukti sensor fisik (`sourceType=iot`). Saat ini simulator HTTP Python dapat mengirim data sintetis ke backend development; firmware ESP32 masih merupakan rencana terpisah.

## Quick start simulator

Dari root repo, siapkan backend dan demo pond:

```powershell
docker compose up -d db backend
docker compose exec backend alembic upgrade head
docker compose exec backend python -m app.scripts.seed_demo
python -m pip install -r iot/simulator/requirements.txt
python -m iot.simulator.send_readings --dry-run
```

Ikuti [`simulator/README.md`](simulator/README.md) untuk menyetel kredensial secara lokal, mengirim batch, memeriksa hasil, dan menjalankan tes. Contoh payload ada di [`simulator/example_reading.json`](simulator/example_reading.json).

**Kontrak:** `POST /api/v1/ponds/{pondId}/readings`, `X-Device-Key`, `recordedAt` dengan offset timezone, unit per parameter (`DO=mg/L`, `PH=null`, `TEMPERATURE=°C`, `SALINITY=ppt`). Respons HTTP `201` tidak otomatis berarti pembacaan valid: periksa `validationStatus`. Endpoint monitoring dapat dibaca dengan Bearer operator/manager, bukan kunci simulator.

Untuk ESP32 fisik, lihat [`esp32/README.md`](esp32/README.md). Kontrak integrasi antarmodul ada di [`../docs/integration-contracts.md`](../docs/integration-contracts.md). Tidak ada prediksi AI maupun kontrol aerator otomatis dalam simulator ini.

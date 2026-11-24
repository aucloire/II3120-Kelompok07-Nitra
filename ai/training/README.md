# Nitrá — Training

Pemilik: AI/ML Developer. Buat script training dan inferensi di sini ketika dataset sudah diaudit.

## Batas minimum

- Horizon awal 60 menit **hanya jika** cadence data mendukungnya.
- Baseline persistence harus diukur terlebih dahulu.
- Model utama dapat menggunakan Random Forest; metode akhir diputuskan berdasarkan hasil evaluasi.
- Hindari leakage: fitur lag/rolling hanya dari waktu input atau sebelumnya. Split train/validation/test dilakukan kronologis.
- Model dan preprocessing untuk DO, PH, TEMPERATURE, SALINITY dievaluasi **independen**; jangan membuat prediksi target yang datanya tidak memadai.
- Simpan metadata: versi model, target, horizon, daftar fitur, data/versi preprocessing, periode training dan test, seed, dependency, serta lokasi artifact.

Antarmuka awal yang **diusulkan**, belum merupakan API backend:

```python
predict(parameter_code: str, history: object) -> float | None
```

Bentuk `history` final dan metadata return harus disepakati dengan Lead Developer sebelum membuat inferensi. Nilai `None` berarti model tidak dapat memberi prediksi yang terverifikasi, bukan nol.

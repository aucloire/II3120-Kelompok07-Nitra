# Nitrá — Scenario-Based Telemetry Simulator v2

Modul: `python -m iot.simulator.scenarios`. Ini **sumber simulasi** untuk presentasi dan pengujian kontrak, bukan data sensor fisik, bukan data latih/ground truth, dan bukan bukti akurasi model AI. Skenario adalah kurva heuristik demonstrasi, **bukan model dinamika oksigen atau aerasi terkalibrasi**. Simulator lama `send_readings.py` tetap tersedia dan tidak diubah.

## Preview: demo 3 jam dalam beberapa detik, tanpa POST

Dari root repository:

```powershell
python -m iot.simulator.scenarios `
  --scenario oxygen_decline `
  --count 37 --cadence-minutes 5 `
  --output ai/artifacts/forecasting/scenario-oxygen-decline.json

# Lihat DO awal sampai akhir (PowerShell)
$demo = Get-Content ai/artifacts/forecasting/scenario-oxygen-decline.json -Raw | ConvertFrom-Json
$demo.samples | ForEach-Object {
  $sample = $_
  $do = $sample.measurements | Where-Object parameterCode -eq 'DO'
  [pscustomobject]@{ Time = $sample.recordedAt; DO = $do.value }
} | Format-Table
```

Preview memberi tepat 37 titik sintetis setiap 5 menit, berakhir pada slot UTC terkini. File JSON diberi `synthetic: true`, `replayOnly: true`, dan `sourceType: simulation`. Preview boleh dipakai membuat grafik D3, tetapi **bukan riwayat sensor yang pernah terjadi**. File output di `ai/artifacts/` diabaikan oleh Git. Pilihan cadence preview: `5` atau `60` menit; `--as-of` opsional menerima ISO 8601 *dengan offset*, khusus preview. Tidak ada resampling, inferensi AI, atau HTTP.

## Skenario

| `--scenario` | Yang divisualisasikan | Catatan kualitas data |
|---|---|---|
| `stable` | fluktuasi DO, pH, suhu, salinitas kecil | baseline demo, bukan jaminan kualitas air |
| `oxygen_decline` | DO ~6.6 → ~2.5 dalam 37 titik; suhu naik perlahan | risiko hipotetis, bukan batas biologis |
| `oxygen_recovery` | DO ~2.5 → ~6.2 | kurva ilustrasi, **tidak** berarti aerator benar-benar diaktifkan |
| `sensor_dropout` | DO sengaja hilang pada sebagian pembacaan; parameter lain tetap ada | jangan ubah data hilang menjadi nol |
| `sensor_flatline` | DO tepat 5.08 konstan | contoh anomali alat, tidak boleh otomatis dianggap aman |
| `sensor_out_of_range` | satu DO bernilai -1 | backend seharusnya menyimpan batch sebagai `invalid` |

Nilai dibuat deterministik berdasarkan urutan sampel dan jumlah sampel. Perbedaan cadence (`5` versus `60`) **mengubah timestamp saja**, bukan mengkalibrasi kurva proses fisik. `sensor_dropout` tetap menghasilkan payload dengan pengukuran pH, suhu, dan salinitas yang valid.

## Mengirim realtime ke backend development (opsional)

`--send` mengaktifkan HTTP POST secara **eksplisit**. Ia selalu memakai waktu pengukuran sekarang, tidak mengirim timestamp historis dari preview. Parameter interval pengiriman adalah *waktu sungguhan dalam detik*. Contoh (setelah mengatur `NITRA_SIMULATION_API_KEY` sesuai `iot/simulator/README.md`):

```powershell
python -m iot.simulator.scenarios --send `
  --scenario oxygen_decline --pond-id P001 --source-id SIM-001 `
  --count 3 --interval-seconds 2
```

**Tiga sampel berjarak dua detik bukan deret 5-menit** dan akan ditolak quality preflight untuk cadence lima menit. Demo cepat sebaiknya memakai mode preview untuk visualisasi skenario dan demo HTTP terpisah untuk memperlihatkan ingestion. Jika ingin 37 pengukuran 5-menit nyata, perlu ~3 jam waktu berjalan; jangan memberi timestamp palsu untuk memaksa preflight ready. Mode `--send` hanya ke localhost development; status HTTP 201 tetap diperiksa melalui `validationStatus`. Tidak ada retry setelah timeout ambigu.

Untuk mengecek seluruh skenario tanpa backend: `python -m unittest discover -s iot/simulator/tests -v`.

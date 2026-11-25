# Nitrá — konsep perangkat fisik (belum dirakit)

**Status:** *concept design / proposed physical architecture*. Ini bukan bukti hardware nyata, prototipe terkalibrasi, atau perangkat siap dipasang di tambak. Gunakan bersama simulasi Wokwi untuk menjelaskan perbedaan **bentuk perangkat yang direncanakan** dan **simulasi fungsional**.

## Arsitektur yang disarankan

Sebuah enclosure elektronik tahan percikan (target IP65, **belum diuji/bersertifikat**) berisi ESP32 DevKit, modul pengkondisi sinyal sensor, layar OLED, dan rangkaian catu daya yang sesuai. Empat kabel melewati cable gland ke area air tambak:

- **DO:** probe dissolved oxygen + modul antarmuka/conditioning yang sesuai (contoh keluarga Gravity DO); output hanya boleh dibaca setelah sesuai rentang ADC dan menjalani kalibrasi.
- **pH:** probe pH + papan antarmuka pH, kompensasi/kalibrasi yang sesuai.
- **Temperature:** probe DS18B20 waterproof, 1-Wire dengan pull-up 4.7 kΩ; selubung probe tidak otomatis berarti seluruh sambungan tahan air.
- **EC:** probe dan modul electrical conductivity dengan rentang yang sesuai tambak payau. **EC bukan pengukuran salinitas langsung**; estimasi ppt memerlukan konversi tervalidasi dan koreksi temperatur.

Diagram `architecture.svg` adalah **diagram blok fungsional**, bukan skema PCB, bukan panduan soldering, dan tidak memvalidasi arus/tegangan semua sensor. Peta pin target disamakan dengan *virtual adapter* Wokwi untuk memudahkan perbandingan, tetapi pin fisik dan output nyata perlu mengikuti datasheet modul yang dipilih.

| Fungsi | GPIO target | Antarmuka | Verifikasi yang belum dilakukan |
|---|---|---|---|
| DO conditioning board | GPIO34 / ADC1 | Analog, rentang tegangan perlu diperiksa | kalibrasi DO, pelindung ADC, noise, salinitas/temperatur |
| pH conditioning board | GPIO35 / ADC1 | Analog, impedansi dan kalibrasi | buffer pH, dua/tiga titik kalibrasi, noise |
| EC conditioning board | GPIO32 / ADC1 | Output modul sesuai spesifikasi | pemilihan rentang EC, kompensasi temperatur, konversi ppt |
| DS18B20 waterproof | GPIO4 | 1-Wire, pull-up 4.7 kΩ | waterproofing konektor, orientasi pin dan supply |
| OLED SSD1306 | GPIO21 SDA, GPIO22 SCL | I2C 3.3 V, alamat 0x3C contoh | voltase modul dan pemasangan enclosure |
| LED status contoh | GPIO2 | Output + resistor sesuai desain | indikasi lokal, bukan alat keselamatan |

## Panduan demo dan langkah ke hardware nyata

1. Tampilkan rendering konsep dan `architecture.svg`: jelaskan ESP32, kotak, lokasi sensor, dan jalur Wi-Fi.
2. Jalankan Wokwi: geser slider virtual dan tekan **D** untuk memicu DO turun sintetis. Jangan klaim itu sinyal probe DO atau sensor terkalibrasi.
3. Jalankan simulator Python HTTP terpisah untuk membuktikan ingestion ke backend; tidak ada koneksi langsung Wokwi → Nitrá backend pada versi ini.
4. Untuk realisasi kelak: pilih spesifikasi sensor yang benar, cek rentang output/isolasi listrik, kalibrasi, kecocokan dengan air payau, desain waterproofing, supply aman, firmware jaringan, proteksi kredensial, dan uji lapangan berdampingan dengan alat rujukan.
5. Aerator **tidak** dikendalikan otomatis oleh perangkat konsep ini.

**Batasan:** probe dan modul contoh belum dipilih/diuji sebagai satu assembly final. Tidak ada klaim sertifikasi IP65 ataupun penggunaan produksi.

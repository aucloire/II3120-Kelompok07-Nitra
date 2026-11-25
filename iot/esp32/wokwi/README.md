# Nitrá — ESP32 Virtual Device (Wokwi)
[Wokwi Simulator](https://wokwi.com/projects/481620929288222721)

**Tujuan:** memperlihatkan **bentuk rangkaian perangkat** yang mungkin digunakan Nitrá saat presentasi D3. Ini prototipe virtual Wokwi, *bukan* firmware sensor fisik yang sudah teruji. Rangkaian ini tidak mengirim data ke backend dan **tidak mengaktifkan aerator**.

## Isi proyek

- `diagram.json`: ESP32 DevKit V1, DS18B20 (suhu air virtual), tiga slide potentiometer analog (proksi DO/pH/salinitas) dan tombol demo penurunan DO, OLED SSD1306, dan LED merah indikator demo.
- `sketch.ino`: pembacaan slider/sensor suhu virtual, tampilan OLED, LED contoh, serta JSON di Serial Monitor.
- `libraries.txt`: OneWire, DallasTemperature, Adafruit GFX Library, Adafruit SSD1306.

Wokwi memang mendukung komponen-komponen tersebut, tetapi **tidak menyediakan tiga probe kualitas air yang terkalibrasi** dalam proyek ini. Slider hanya memetakan posisi analog secara linier pada skala ilustratif, sehingga nilai berlabel mg/L, pH, dan ppt di layar **bukan hasil kalibrasi sensor**. DS18B20 pun merupakan sensor yang diemulasikan Wokwi.

## Menjalankan di browser

1. Buka [Wokwi ESP32 project baru](https://wokwi.com/projects/new/esp32).
2. Buka tab `diagram.json` dan ganti isinya dengan `diagram.json` dari folder ini.
3. Buka tab `sketch.ino` dan ganti isinya dengan `sketch.ino` dari folder ini.
4. Tambahkan library `OneWire`, `DallasTemperature`, `Adafruit GFX Library`, dan `Adafruit SSD1306` lewat Library Manager, atau gunakan isi `libraries.txt` pada proyek.
5. Klik **Start Simulation (▶)**. Lihat layar OLED dan Serial Monitor. Geser **potDO**: di posisi rendah LED demo menyala; naikkan untuk mematikannya. Tekan tombol biru **Demo DO decline** atau tombol keyboard **D** untuk menurunkan DO sintetis secara bertahap selama kira-kira 30 detik hingga 2.4 pada skala ilustratif; LED menyala di bawah nilai demo 3.5. Tekan D lagi untuk kembali ke slider. Klik sensor DS18B20 untuk mengubah suhu virtual.
6. Simpan proyek di akun Wokwi-mu untuk mendapatkan URL proyek yang benar-benar dapat dibagikan pada presentasi. Repository ini tidak berisi URL proyek Wokwi yang sudah dipublikasikan.

> Jika ingin menjalankan lewat Wokwi for VS Code / PlatformIO, dibutuhkan setup firmware/`wokwi.toml` tersendiri. File di folder ini ditujukan untuk editor browser Wokwi.

## Pemetaan pin

| Perangkat virtual | Pin ESP32 | Keterangan |
|---|---|---|
| DS18B20 DQ | GPIO4 | 1-Wire, resistor pull-up 4.7kΩ ke 3V3 |
| Slider virtual DO SIG | GPIO34 | input analog ADC1; proksi sensor, bukan probe |
| Slider virtual pH SIG | GPIO35 | input analog ADC1; proksi sensor, bukan probe |
| Slider virtual EC/salinitas SIG | GPIO32 | input analog ADC1; tidak mengukur EC fisik |
| OLED SDA/SCL | GPIO21 / GPIO22 | I2C 0x3C |
| LED indikator | GPIO2 | resistor 330Ω, demonstrasi DO rendah saja |
| Tombol DO decline | GPIO25 | `INPUT_PULLUP` ke GND; toggle skenario sintetis |

GPIO34, GPIO35, dan GPIO32 dipilih dari ADC1 pada ESP32. Rangkaian benar-benar memperlihatkan wiring; namun **susunan perangkat lapangan** akan membutuhkan probe/board conditioning DO/pH/salinitas, enclosure tahan air, catu daya aman, instalasi, kalibrasi, jaringan, dan pengujian lapangan yang belum dikerjakan.

## Kontrak & batas demonstrasi

Serial Monitor menampilkan JSON bertipe `nitra_wokwi_preview_v1`, bersumber `sourceType=simulation` dan `sourceIdentifier=WOKWI-001`. JSON hanya memuat **uptimeMs**, tanpa `recordedAt` timezone-aware. Artinya **JSON serial tersebut sengaja BUKAN payload valid untuk POST ingestion**. Jangan menambahkan waktu palsu atau mengubah labelnya menjadi `iot` untuk dipakai seolah-olah data fisik.

Untuk memperlihatkan *backend ingestion* gunakan simulator HTTP Python di `iot/simulator/send_readings.py` atau scenario-based runner `iot/simulator/scenarios.py`, dengan kredensial development yang disimpan di environment lokal. Demo Wokwi (bentuk perangkat) dan simulator HTTP (aliran data) adalah dua bukti yang berbeda dan keduanya berlabel simulasi.

**Bukti yang sebaiknya disimpan:** tangkapan layar wiring + OLED, perubahan knop DO dan LED, serta keluaran Serial Monitor (tanpa kredensial). Jangan mengklaim uji firmware Wokwi berhasil sebelum kamu menjalankannya di situs Wokwi.

## Perbedaan dengan konsep perangkat fisik

- **Wokwi:** input DO/pH/EC berupa slider, suhu DS18B20 virtual, OLED dan LED aktif; D memulai skenario DO turun dalam waktu demo ~30 detik. Itu **bukan** prediksi AI atau perubahan nyata di tambak.
- **Perangkat rencana:** ESP32 dalam enclosure terlindung percikan, modul pengkondisi sinyal masing-masing untuk probe DO/pH/EC, serta probe suhu waterproof. Lihat `../physical-concept/README.md` dan `../physical-concept/architecture.svg`.
- **Belum diimplementasikan:** rangkaian elektronik nyata, pengukuran/calibration, pengiriman Wi-Fi dari Wokwi, dan kontrol aerator. JSON Serial Monitor hanyalah preview.

### Demo dua menit (presentasi)

1. Start Simulation; lihat empat parameter di OLED berlabel virtual.
2. Tekan **D** untuk menunjukkan penurunan DO sintetis dan LED merah; tekan D lagi untuk kembali ke slider.
3. Geser DO/pH/EC dan ubah suhu DS18B20.
4. Tampilkan diagram konsep perangkat fisik sebagai *next implementation*, bukan hasil pengujian hardware.

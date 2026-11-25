# Nitrá — ESP32 Virtual Device (Wokwi)
[Wokwi Simulator](https://wokwi.com/projects/481620929288222721)

**Tujuan:** memperlihatkan **bentuk rangkaian perangkat** yang mungkin digunakan Nitrá saat presentasi D3. Ini prototipe virtual Wokwi, *bukan* firmware sensor fisik yang sudah teruji. Secara default rangkaian ini hanya mencetak JSON Serial Monitor; integrasi lokal via relay sekarang **opsional** dan tetap **tidak mengaktifkan aerator**.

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

> File di folder ini ditujukan untuk editor browser Wokwi; penggunaan Wokwi for VS Code membutuhkan setup firmware/`wokwi.toml` tersendiri. Private Gateway pada Wokwi VS Code bisa dipakai untuk mode HTTP jika sudah terkonfigurasi.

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

Untuk memperlihatkan *backend ingestion* bisa gunakan relay `iot/esp32/wokwi/bridge.py` dengan capture Serial Monitor atau Private Gateway, atau simulator HTTP Python yang tetap tersedia di `iot/simulator/send_readings.py` dan `iot/simulator/scenarios.py`. Semua sumber diberi label simulasi.

**Bukti yang sebaiknya disimpan:** tangkapan layar wiring + OLED, perubahan knop DO dan LED, serta keluaran Serial Monitor (tanpa kredensial). Jangan mengklaim uji firmware Wokwi berhasil sebelum kamu menjalankannya di situs Wokwi.

## Perbedaan dengan konsep perangkat fisik

- **Wokwi:** input DO/pH/EC berupa slider, suhu DS18B20 virtual, OLED dan LED aktif; D memulai skenario DO turun dalam waktu demo ~30 detik. Itu **bukan** prediksi AI atau perubahan nyata di tambak.
- **Perangkat rencana:** ESP32 dalam enclosure terlindung percikan, modul pengkondisi sinyal masing-masing untuk probe DO/pH/EC, serta probe suhu waterproof. Lihat `../physical-concept/README.md` dan `../physical-concept/architecture.svg`.
- **Belum diimplementasikan:** rangkaian elektronik nyata, pengukuran/calibration, autentikasi kuat perangkat-relay, dan kontrol aerator. Pengiriman Wokwi melalui gateway lokal bersifat opsional, bukan koneksi sensor lapangan.

### Demo dua menit (presentasi)

1. Start Simulation; lihat empat parameter di OLED berlabel virtual.
2. Tekan **D** untuk menunjukkan penurunan DO sintetis dan LED merah; tekan D lagi untuk kembali ke slider.
3. Geser DO/pH/EC dan ubah suhu DS18B20.
4. Tampilkan diagram konsep perangkat fisik sebagai *next implementation*, bukan hasil pengujian hardware.

## Integrasi virtual Wokwi → backend Nitrá (opsional, development saja)

**Alur baru:** `ESP32 Wokwi (virtual sliders) → local Python relay (localhost:8765) → Nitrá POST /api/v1/ponds/P001/readings`. Relay menerima *preview frame*, memvalidasi parameter/satuan/identitas, lalu menambahkan timestamp UTC **dari laptop** sebelum diteruskan. Identitas backend tetap **`sourceType=simulation`, `sourceIdentifier=WOKWI-001`**, bukan perangkat IoT fisik. Backend API key **tidak pernah berada di sketch Wokwi**.

Ada **dua cara** menjalankannya. Keduanya hanya untuk `APP_ENV=development` dengan backend lokal dan demo pond; bila DO simulasi rendah, threshold alert aktual di *pond development* mungkin bereaksi. Tidak ada prediksi AI operasional atau perintah aerator otomatis dari relay.

### A. Browser Wokwi gratis: copy Serial Monitor → kirim snapshot

Browser Wokwi menggunakan *Public IoT Gateway* yang **tidak dapat mengakses localhost**, jadi jangan menganggap `WiFi.begin()` otomatis dapat mengirim ke backend PC. <https://docs.wokwi.com/guides/esp32-wifi>

1. Biarkan `#define NITRA_RELAY_ENABLED 0` pada `sketch.ino`. Mulai simulasi dan tekan **D** / geser slider.
2. Salin **satu baris JSON** yang berawalan `{"kind":"nitra_wokwi_preview_v1"` dari Serial Monitor ke file `wokwi-serial.txt` di Downloads. Kamu boleh menyalin seluruh output Serial Monitor jika jumlahnya kurang dari 1 MB; parser memilih **satu frame JSON terakhir**.
3. Dari root repo, instal `python -m pip install -r iot/simulator/requirements.txt`, lalu preview tanpa mengirim HTTP:

```powershell
python -m iot.esp32.wokwi.bridge --file "$HOME\Downloads\wokwi-serial.txt"
```

4. Jika backend development sudah berjalan dan key simulator cocok, aktifkan forward **satu snapshot**:

```powershell
# Key development diset di environment secara lokal, bukan di sketch / argumen CLI.
# Harus cocok dengan NITRA_INGEST_API_KEY (fallback) atau mapping key WOKWI-001.
python -m iot.esp32.wokwi.bridge --file "$HOME\Downloads\wokwi-serial.txt" --send --pond-id P001
```

Perintah `--send` membutuhkan `NITRA_SIMULATION_API_KEY` yang sudah terset di PowerShell. Program hanya mengirim **frame terakhir sekali**, bukan seluruh riwayat serial. Ulangi dengan snapshot baru jika ingin memperlihatkan pembacaan berubah di dashboard.

### B. Live otomatis: Private Wokwi IoT Gateway

Jalur otomatis memerlukan **Private IoT Gateway** yang bisa mengakses `host.wokwi.internal` dari browser Wokwi (**fitur berbayar** menurut dokumentasi resmi) atau setup Wokwi for VS Code yang menyediakan gateway tersebut. <https://docs.wokwi.com/guides/esp32-wifi> dan <https://docs.wokwi.com/vscode/project-config>.

1. Pada `sketch.ino`, ubah **hanya** `#define NITRA_RELAY_ENABLED 0` menjadi `1`. Jangan masukkan API key atau URL backend publik dalam sketch.
2. Siapkan backend development, demo pond dan `NITRA_SIMULATION_API_KEY` lokal. Jika backend menggunakan `NITRA_SIMULATION_API_KEYS_JSON`, pastikan ada mapping untuk **`WOKWI-001`**.
3. Jalankan ini dari root repo pada terminal PowerShell terpisah:

```powershell
# Tes relay tanpa mengirim ke database:
python -m iot.esp32.wokwi.bridge --port 8765

# Saat siap mengirim data simulasi, hentikan relay preview dengan Ctrl+C
# lalu start ulang secara eksplisit dengan forwarding:
python -m iot.esp32.wokwi.bridge --send --port 8765 --pond-id P001
```

4. Aktifkan *Private IoT Gateway* di Wokwi dan jalankan simulasi. ESP32 bergabung ke `Wokwi-GUEST`, lalu POST ke `http://host.wokwi.internal:8765/telemetry` setiap ~7,5 detik. Serial Monitor menampilkan `NITRA RELAY: HTTP status 200` jika relay menerima frame. Mode preview juga membalas HTTP 200 tetapi **tidak** meneruskan pembacaan; untuk demo dashboard, pastikan server dibuka dengan `--send`.
5. Jalankan `Get-Content` histori via aplikasi/dashboard Nitrá dan cek `sourceIdentifier=WOKWI-001`. Nilai dari Wokwi bukan bukti kalibrasi. Setelah demo, hentikan relay dengan Ctrl+C dan jalankan `Remove-Item Env:NITRA_SIMULATION_API_KEY`.

**Keamanan dan batasan:** relay hanya bind `127.0.0.1`, menerima `POST /telemetry` JSON ukuran kecil, menolak identitas non-simulasi, satuan salah, timestamp dari perangkat, duplikat frame, dan pengiriman terlalu rapat. Backend key hanya dibaca dari environment host ketika `--send`. Tidak ada mekanisme autentikasi kuat antara Wokwi dan relay: **gunakan hanya pada laptop development yang dipercaya, jangan port-forward/ekspos port 8765 ke internet**. Jika pengiriman timeout, relay **tidak mengulang POST otomatis** agar tidak menggandakan reading. Frame serial bukan input AI yang tervalidasi; tiga pembacaan cepat tidak memenuhi cadence preflight 5 menit.

**Tes (offline):**

```powershell
python -m unittest discover -s iot/esp32/wokwi/tests -v
python -m unittest discover -s iot/simulator/tests -v
```

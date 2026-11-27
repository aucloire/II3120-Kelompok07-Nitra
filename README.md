
# Nitrá
### Prototipe Layanan Pemantauan dan Prediksi Kualitas Air Budidaya Berbasis Internet of Things dan Artificial Intelligence

**Tugas Besar II3120 — Layanan Sistem dan Teknologi Informasi**  
**Kelompok 07 — Institut Teknologi Bandung**  
**Nitrá — Prototype and Testing | 2026** <br>
**Anggota Kelompok:**
| Nama Lengkap | NIM | Peran |
| :--- | :---: | ---: |
| Keira Amelie Hanayesha | 18224003 |  |
| Keisha Daffa Aryani | 18224009 |  |
| Aldyto Rafif Abhinaya | 18224043 |  |
| Ellaine Juvina | 18224071 |  |
| Stephanie Mae | 18224117 |  |
| Firanti Naulia Fasya | 18224119 |  |

---

## Abstrak

Nitrá merupakan rancangan layanan digital untuk mendukung pengelolaan kualitas air pada kegiatan budidaya ikan dan udang di kolam atau tambak melalui integrasi teknologi **Internet of Things (IoT)** dan **Artificial Intelligence (AI)**.

Sistem ini dirancang untuk mengakuisisi, menyimpan, memvalidasi, memantau, dan menganalisis empat parameter kualitas air utama, yaitu **dissolved oxygen (DO), pH, temperatur, dan salinitas**. Selain menilai kondisi aktual berdasarkan ambang batas yang dapat dikonfigurasi, Nitrá dirancang untuk menghasilkan prediksi setiap parameter secara independen, menampilkan peringatan, memberikan rekomendasi berbasis aturan, dan mendukung pencatatan tindakan penanganan oleh pengelola.

Nitrá menerapkan prinsip *human-in-the-loop*, yaitu keputusan operasional tetap berada pada pengguna yang berwenang. Prediksi dan rekomendasi merupakan informasi pendukung pengambilan keputusan, bukan dasar untuk mengaktifkan peralatan tambak secara otomatis.

Repository ini digunakan untuk mengembangkan dan menguji prototipe Nitrá pada mata kuliah II3120. Implementasi mengacu pada model proses bisnis, spesifikasi layanan SOAML, kontrak REST API, dan ruang lingkup prototipe yang telah dirumuskan pada Deliverable 2.

**Panduan penggunaan:**

- [Demonstrasi aplikasi dengan AI dan data sintetis](ai/demo/README.md), termasuk [konfigurasi prototipe hosted](ai/demo/README.md#hosted-prototype).
- [Ringkasan modul AI](ai/README.md), [reproduksi penelitian](ai/forecasting/README.md), dan [hasil penelitian](ai/forecasting/RESULTS.md).
- [Panduan verifikasi dan bukti pengujian](docs/test-cases/README.md).
- [Optimasi implementasi, hasil verifikasi E2E, dan batasan pengukuran kinerja](docs/test-cases/optimization-verification.md).
- [Integrasi IoT dan perangkat fisik](iot/README.md).

**Kata kunci:** Internet of Things, Artificial Intelligence, aquaculture, water quality monitoring, forecasting, REST API, service-oriented architecture.

## 1. Latar Belakang

Kualitas air merupakan salah satu faktor yang memengaruhi keberlangsungan kegiatan budidaya perairan. Perubahan parameter seperti oksigen terlarut, pH, temperatur, dan salinitas dapat memerlukan pemeriksaan serta tindakan operasional dari pengelola.

Pemantauan yang bergantung pada pengukuran manual dan pemeriksaan berkala memiliki keterbatasan, khususnya dalam hal kontinuitas pencatatan, ketersediaan riwayat pengukuran, dan identifikasi perubahan kondisi sejak dini.

Berdasarkan permasalahan tersebut, Nitrá dikembangkan sebagai prototipe sistem informasi yang mengintegrasikan sumber pengukuran IoT, penilaian kondisi aktual, pemodelan prediktif, serta dukungan keputusan operasional dalam satu alur layanan.

Prototipe ini berorientasi pada pembuktian kelayakan integrasi teknologi dan kesesuaian fungsional terhadap rancangan sistem, bukan pada klaim kesiapan penggunaan komersial.

## 2. Tujuan Pengembangan

Pengembangan prototipe Nitrá memiliki tujuan sebagai berikut:

1. Mengimplementasikan proses akuisisi, validasi, penyimpanan, dan penyajian data kualitas air.
2. Menyediakan penilaian kondisi aktual berdasarkan nilai parameter dan konfigurasi ambang batas.
3. Mengintegrasikan model AI untuk memprediksi DO, pH, temperatur, dan salinitas secara terpisah.
4. Menyediakan peringatan dan rekomendasi penanganan berdasarkan hasil penilaian.
5. Mendukung pencatatan keputusan, penugasan, dan evaluasi tindakan penanganan.
6. Menguji integrasi antarkomponen layanan menggunakan skenario serta bukti pengujian yang terdokumentasi.

## 3. Ruang Lingkup Prototipe

### 3.1 Fitur Prioritas Utama (P1)

Ruang lingkup utama pengembangan meliputi:

- Akuisisi dan validasi pembacaan kualitas air multiparameter.
- Penyajian pembacaan terbaru dan riwayat pengukuran.
- Konfigurasi ambang batas dan penilaian kondisi aktual.
- Prediksi AI independen untuk DO, pH, dan temperatur pada demonstrasi sintetis. Salinitas tetap tidak tersedia.
- Informasi kesiapan prediksi, horizon, waktu prediksi, dan risiko.
- Peringatan kondisi abnormal berdasarkan data yang valid.
- Rekomendasi penanganan berbasis aturan.
- Pencatatan tindakan dan evaluasi setelah penanganan.
- Pengamanan akses dan pencatatan perintah yang relevan terhadap keselamatan sistem.

### 3.2 Fitur Prioritas Kedua (P2)

Fitur berikut direncanakan dalam implementasi terbatas, sesuai ketersediaan waktu dan perangkat:

- Pemantauan status perangkat dan kualitas konektivitas data.
- Pengelolaan konteks budidaya.
- Pengendalian aerator oleh pengguna yang berwenang, dilengkapi status perintah dan tingkat konfirmasi yang eksplisit.

### 3.3 Di Luar Ruang Lingkup MVP

Pengembangan awal tidak mencakup:

- Pengaktifan aerator secara otomatis berdasarkan hasil prediksi AI.
- Penambahan parameter kualitas air secara dinamis sebagai fitur utama.
- Penyediaan layanan produksi berskala besar.
- Jaminan akurasi prediksi untuk seluruh kondisi geografis dan seluruh jenis budidaya.
- Verifikasi keadaan fisik aktuator tanpa perangkat atau mekanisme konfirmasi yang memadai.

Demonstrasi aplikasi menggunakan P001 dengan pengukuran sintetis DO, pH, dan temperatur, model AI terlatih, serta controller aerator perangkat lunak. P-HYBRID dipisahkan untuk integrasi sensor pH dan temperatur fisik serta DO sintetis. Tidak ada klaim validasi model pada kolam fisik.

## 4. Landasan Perancangan

Implementasi Nitrá mengacu pada empat kelompok artefak rancangan Deliverable 2.

### 4.1 Business Process Model and Notation (BPMN)

Sistem mendukung empat subproses utama:

1. Akuisisi dan Validasi Data IoT.
2. Penilaian Kondisi dan Risiko Kualitas Air Multiparameter.
3. Peringatan dan Rekomendasi Penanganan.
4. Pelaksanaan dan Evaluasi Penanganan.

Penilaian kondisi aktual harus tetap dapat dilakukan sekalipun prediksi AI tidak tersedia.

### 4.2 Service-Oriented Architecture Modeling Language (SOAML)

Nitrá menerapkan tujuh layanan logis:

| No. | Layanan | Tanggung jawab |
|---|---|---|
| 1 | Water Quality Monitoring Service | Menerima dan menyajikan pengukuran |
| 2 | Actual Water Quality Assessment Service | Memvalidasi dan menilai kondisi aktual |
| 3 | Prediction Service | Mengelola kesiapan dan hasil prediksi |
| 4 | Alert Service | Menyajikan peringatan kondisi |
| 5 | Recommendation Service | Menyediakan rekomendasi penanganan |
| 6 | Treatment Evaluation Service | Mencatat dan mengevaluasi tindakan |
| 7 | Aerator Control Service | Mengelola perintah aerator yang terotorisasi |

Tujuh layanan tersebut merupakan batas fungsional dalam rancangan. Pada prototipe, layanan dapat diimplementasikan sebagai modul-modul dalam satu backend (*modular monolith*) tanpa memerlukan tujuh microservice terpisah.

### 4.3 REST API

Antarmuka layanan mengikuti kontrak API Deliverable 2 BAB 3.3 dengan prefix:

`/api/v1`

### 4.4 Ketertelusuran Kebutuhan

Setiap implementasi fitur dan skenario pengujian harus dapat dipetakan ke kebutuhan fungsional maupun nonfungsional pada Deliverable 2, terutama TR-F01–TR-F12 dan TR-N01–TR-N09.

Perubahan dari kontrak rancangan harus didokumentasikan beserta alasan, dampak, dan persetujuan pengelola integrasi.

## 5. Arsitektur Sistem

### 5.1 Arsitektur Konseptual

Aliran data utama dalam sistem:

```text
Sumber Data
  ├── ESP32 / Sensor IoT
  ├── Simulator IoT
  └── Input Manual
         │
         ▼
   FastAPI REST API
         │
         ├── Monitoring & Validation
         ├── Actual Assessment
         ├── Prediction Integration
         ├── Alerts & Recommendations
         ├── Treatment Evaluation
         └── Aerator Control
         │
         ▼
      PostgreSQL
         ▲
         │
   React Dashboard
```

Pipeline pelatihan model AI dijalankan secara terpisah dari proses permintaan dashboard. Model yang sudah dievaluasi dapat diintegrasikan ke backend untuk inferensi.

### 5.2 Prinsip Arsitektur

Nitrá menerapkan prinsip berikut:

- **Separation of concerns:** akuisisi, penilaian, prediksi, dan pengambilan tindakan memiliki tanggung jawab berbeda.
- **API contract first:** antarmuka komponen harus mengikuti spesifikasi Deliverable 2.
- **Data traceability:** hasil pengukuran menyimpan identitas sumber dan waktu pencatatan.
- **Graceful degradation:** kegagalan atau ketidaksiapan AI tidak menghentikan penilaian kondisi aktual.
- **Human-in-the-loop:** tindakan terhadap aerator memerlukan keputusan pengguna yang berwenang.
- **Reproducibility:** environment, migrasi skema, pengujian, dan evaluasi model harus dapat dijalankan ulang.

## 6. Teknologi

| Lapisan | Teknologi | Penggunaan |
|---|---|---|
| Frontend | React, Vite | Dashboard monitoring dan interaksi pengguna |
| Backend | Python, FastAPI, Uvicorn | REST API dan logika layanan |
| Database | PostgreSQL | Penyimpanan data operasional |
| ORM dan migrasi | SQLAlchemy, Alembic | Pemodelan dan perubahan skema |
| AI | Python, scikit-learn | Pemodelan prediktif dan evaluasi |
| IoT | ESP32 atau simulator | Pengiriman data pengukuran |
| Containerization | Docker, Docker Compose | Konsistensi environment pengembangan |
| Testing | pytest, HTTPX, Ruff | Pengujian backend dan pemeriksaan kode |
| Collaboration | Git, GitHub, GitHub Actions | Version control dan continuous integration |

Teknologi tambahan dapat diperkenalkan jika terdapat kebutuhan yang terukur. Penggunaan message broker, distributed task queue, maupun infrastruktur orkestrasi tidak menjadi prasyarat untuk MVP.

## 7. Struktur Repository

Struktur utama proyek:

```text
II3120-Kelompok07-Nitra/
├── .github/
│   ├── workflows/
│   │   └── ci.yml
│   ├── CODEOWNERS
│   └── pull_request_template.md
├── ai/
│   ├── data/
│   ├── forecasting/
│   │   └── tests/
│   └── artifacts/
├── backend/
│   ├── app/
│   │   ├── api/
│   │   │   └── v1/
│   │   ├── core/
│   │   ├── models/
│   │   ├── schemas/
│   │   ├── services/
│   │   ├── jobs/
│   │   ├── db.py
│   │   └── main.py
│   ├── migrations/
│   ├── tests/
│   ├── Dockerfile
│   ├── requirements.txt
│   └── alembic.ini
├── frontend/
│   ├── src/
│   ├── package.json
│   └── vite.config.js
├── iot/
│   ├── esp32/
│   └── simulator/
├── docs/
│   ├── api-contract/
│   ├── test-cases/
│   ├── evidence/
│   ├── architecture.md
│   ├── data-sourcing.md
│   └── iot-options.md
├── .env.example
├── .dockerignore
├── .gitignore
├── CONTRIBUTING.md
├── docker-compose.yml
└── README.md
```

**Keterangan:** direktori tersebut memuat kombinasi modul yang sudah disiapkan dan lokasi untuk implementasi yang masih direncanakan. Keberadaan direktori tidak berarti fitur di dalamnya sudah diimplementasikan.

## 8. Instalasi dan Konfigurasi Lokal

### 8.1 Prasyarat

Pengembang memerlukan:

- Git dan akses ke repository GitHub privat.
- Docker Engine atau Docker Desktop.
- Docker Compose v2.
- Code editor, misalnya Visual Studio Code.
- Koneksi internet untuk mengunduh image Docker dan dependency.

Python serta Node.js dapat dijalankan melalui container; instalasi langsung di host bersifat opsional untuk workflow lokal tertentu.

### 8.2 Mengambil Repository

```bash
git clone https://github.com/aucloire/II3120-Kelompok07-Nitra.git
cd II3120-Kelompok07-Nitra
```

Repository bersifat privat. Collaborator memerlukan akses yang diberikan oleh pengelola repository.

### 8.3 Menyiapkan Environment

Linux/macOS:

```bash
cp .env.example .env
```

Windows PowerShell:

```powershell
Copy-Item .env.example .env
```

Isi awal `.env`:

```dotenv
FRONTEND_PORT=5174
BACKEND_PORT=8002
DB_PORT=5434

POSTGRES_DB=nitra
POSTGRES_USER=nitra
POSTGRES_PASSWORD=change_this_local_only

DATABASE_URL=postgresql+psycopg://nitra:change_this_local_only@localhost:5434/nitra

APP_ENV=development
LOG_LEVEL=INFO
VITE_API_BASE_URL=http://localhost:8002/api/v1
NITRA_JWT_SECRET=<isi_dengan_secret_acak_minimum_32_byte>
NITRA_JWT_TTL_MINUTES=60
NITRA_CORS_ORIGINS=http://localhost:5174,http://127.0.0.1:5174
```

Gunakan password lokal berbeda dari nilai contoh; isi `NITRA_JWT_SECRET` dengan nilai acak yang kuat, bukan placeholder. Buat akun manager/operator sesuai [`docs/security.md`](docs/security.md). File `.env` tidak boleh dimasukkan ke Git.

Dalam Docker Compose, backend memperoleh alamat database internal dengan hostname `db` dan port `5432`. Alamat `localhost:5434` digunakan oleh aplikasi atau database client yang berjalan langsung di komputer host.

### 8.4 Menjalankan Aplikasi

```bash
docker compose up -d --build
```

Periksa status:

```bash
docker compose ps
```

Akses development:

| Komponen | URL |
|---|---|
| Frontend | http://localhost:5174 |
| Backend API | http://localhost:8002 |
| Swagger UI | http://localhost:8002/docs |
| Health check | http://localhost:8002/health |
| Readiness check | http://localhost:8002/ready |
| PostgreSQL dari host | localhost:5434 |

Konfigurasi port di atas mengasumsikan port host frontend sudah disesuaikan menjadi `5174:5173` dan origin `5174` telah diizinkan oleh CORS backend.

Jika port host lain mengalami konflik, mapping port dapat disesuaikan tanpa mengganti port komunikasi internal antarkontainer.

### 8.5 Menghentikan Aplikasi

```bash
docker compose down
```

Perintah tersebut menghentikan dan menghapus container proyek, tetapi mempertahankan named volume database.

**Peringatan:** `docker compose down -v` juga menghapus named volume yang dikelola Compose, termasuk data PostgreSQL lokal. Jangan menjalankan perintah tersebut ketika terdapat data yang perlu dipertahankan.

## 9. Pengelolaan Database

### 9.1 Inisialisasi

Container PostgreSQL menginisialisasi database dan role berdasarkan konfigurasi `POSTGRES_DB`, `POSTGRES_USER`, dan `POSTGRES_PASSWORD` pada startup pertama ketika direktori data masih kosong.

Pengembang tidak perlu membuat database secara manual untuk menjalankan foundation.

### 9.2 Koneksi Database

Melalui Docker:

```bash
docker compose exec db psql -U nitra -d nitra
```

Untuk memeriksa koneksi:

```sql
SELECT current_database(), current_user;
```

Untuk menampilkan tabel:

```sql
\dt
```

### 9.3 Migrasi Skema

Perubahan struktur database dikelola menggunakan Alembic.

Prinsip pengelolaan skema:

1. Model data dirancang berdasarkan kontrak kebutuhan dan API.
2. Perubahan skema direpresentasikan dalam file migration.
3. Perubahan migration ditinjau sebelum diterapkan secara bersama.
4. Data contoh dan fixture tidak dianggap sebagai data produksi atau bukti hasil eksperimen.

**Status migration backend:** migration Alembic untuk model bisnis, prediksi, aerator, dan akun pengguna tersedia. Jalankan `docker compose exec backend alembic upgrade head` pada database development masing-masing.

### 9.4 Database untuk Collaborator

Setiap pengembang secara default menjalankan PostgreSQL lokal sendiri melalui Docker Compose.

Keseragaman struktur database dipertahankan melalui migration yang dibagikan dalam repository, bukan melalui penggunaan satu database di laptop Lead Developer.

Environment integrasi dengan database bersama dapat disiapkan secara terpisah setelah kebutuhan pengujian antarkomponen ditentukan.

## 10. Kontrak REST API

Seluruh endpoint bisnis mengikuti prefix `/api/v1`.

Daftar endpoint berdasarkan rancangan Deliverable 2:

| Method | Endpoint | Deskripsi |
|---|---|---|
| GET | `/ponds` | Daftar kolam |
| POST | `/ponds/{pondId}/readings` | Mencatat pengukuran |
| GET | `/ponds/{pondId}/readings/latest` | Pengukuran terbaru dan status aktual |
| GET | `/ponds/{pondId}/readings` | Riwayat pengukuran |
| GET | `/ponds/{pondId}/thresholds` | Mengambil ambang batas |
| PATCH | `/ponds/{pondId}/thresholds` | Memperbarui ambang batas |
| GET | `/ponds/{pondId}/predictions/latest` | Hasil prediksi terbaru |
| GET | `/ponds/{pondId}/alerts` | Daftar peringatan |
| GET | `/ponds/{pondId}/recommendations` | Rekomendasi penanganan |
| POST | `/ponds/{pondId}/actions` | Membuat tindakan penanganan |
| PATCH | `/ponds/{pondId}/actions/{actionId}` | Memperbarui tindakan |
| GET | `/ponds/{pondId}/actions` | Riwayat tindakan |
| GET | `/ponds/{pondId}/devices/status` | Status perangkat |
| GET | `/ponds/{pondId}/context` | Konteks budidaya |
| PATCH | `/ponds/{pondId}/context` | Memperbarui konteks budidaya |
| POST | `/ponds/{pondId}/aerators/{aeratorId}/commands` | Mengirim perintah aerator |
| GET | `/ponds/{pondId}/aerators/{aeratorId}/status` | Status aerator |
| GET | `/ponds/{pondId}/aerators/{aeratorId}/commands/{commandId}` | Status perintah aerator |

**Status implementasi API:** 18 endpoint bisnis di atas sudah diimplementasikan. Autentikasi pengguna menggunakan `POST /api/v1/auth/login` dan `GET /api/v1/auth/me` di luar 18 endpoint bisnis. Prediksi demonstrasi berasal dari model sintetis terlatih. Perintah aerator dapat dikonfirmasi oleh controller perangkat lunak tanpa mengklaim konfirmasi fisik.

Endpoint teknis `/health` dan `/ready` disediakan untuk pemeriksaan aplikasi dan koneksi database. Lihat [`docs/security.md`](docs/security.md) untuk konfigurasi akun dan JWT.

### 10.1 Konvensi Data

- Payload menggunakan JSON.
- Field menggunakan gaya `camelCase`.
- Timestamp mengikuti ISO 8601 dengan informasi zona waktu.
- Pengukuran menyertakan identitas kolam, parameter, nilai, satuan, waktu, dan asal data.
- Data tidak valid atau tidak tersedia tidak boleh diperlakukan otomatis sebagai kondisi aman.
- Endpoint pembacaan prediksi menggunakan hasil yang telah diproses dan disimpan; pemanggilan GET tidak harus menjalankan training atau prediksi ulang.

## 11. Modul IoT

### 11.1 Parameter Pengukuran

| Parameter | Kode | Satuan |
|---|---|---|
| Dissolved Oxygen | `DO` | mg/L |
| Derajat keasaman | `PH` | Tidak berdimensi |
| Temperatur | `TEMPERATURE` | °C |
| Salinitas | `SALINITY` | ppt |

### 11.2 Alternatif Perangkat

Pendekatan IoT dalam prototipe dapat melibatkan:

- ESP32 dengan sensor fisik yang tersedia dan telah diuji.
- Simulator ESP32.
- Pengirim data simulasi berbasis script untuk pengujian integrasi backend.

Pemilihan perangkat akhir dan pembuktian pengukuran fisik akan didokumentasikan pada laporan pengujian.

### 11.3 Ketertelusuran Data

Setiap pengukuran harus mempertahankan informasi asal data, misalnya `iot`, `manual`, atau `simulation`, sesuai kontrak yang disepakati.

Apabila satu perangkat hanya mengukur sebagian parameter secara fisik, data simulasi untuk parameter lainnya tidak boleh diklaim sebagai hasil pembacaan sensor yang sama.

## 12. Modul Artificial Intelligence

### 12.1 Tujuan Prediksi

Modul AI dirancang untuk memprediksi nilai masa depan dari empat parameter kualitas air secara terpisah:

- DO.
- pH.
- Temperatur.
- Salinitas.

Metode awal yang direncanakan adalah *Random Forest Regressor*. Pemilihan metode akhir harus mempertimbangkan kecukupan data dan hasil evaluasi eksperimental.

### 12.2 Kesiapan Data

Model setiap parameter memiliki status kesiapan tersendiri.

Jika dataset tidak memadai untuk satu parameter, prediksi parameter tersebut harus dilaporkan tidak tersedia tanpa menghentikan fungsi penilaian kondisi aktual maupun prediksi parameter lain yang telah memenuhi kriteria.

### 12.3 Evaluasi

Evaluasi model menggunakan pemisahan data berdasarkan urutan waktu dan metrik yang dilaporkan untuk masing-masing parameter, meliputi:

- Mean Absolute Error (MAE).
- Root Mean Squared Error (RMSE).
- Horizon prediksi.
- Versi model.
- Periode data pelatihan dan pengujian.
- Perbandingan terhadap baseline sederhana jika relevan.

Apabila sistem mengklaim kemampuan peringatan dini prediktif, evaluasi perlu diperluas dengan metrik seperti precision, recall, false alarm, dan lead time yang sesuai dengan rancangan pengujian.

### 12.4 Reproduksibilitas

Pipeline AI perlu mendokumentasikan sumber dataset, lisensi, preprocessing, pembagian data, konfigurasi model, parameter pelatihan, serta hasil evaluasi.

Data mentah yang besar dan model hasil pelatihan tidak perlu disimpan langsung dalam Git apabila terdapat mekanisme penyimpanan artefak yang lebih sesuai.

**Status implementasi:** model DO, pH, dan temperatur terlatih pada data sintetis menghasilkan prediksi 60 menit melalui layanan backend yang sudah ada. Peringatan prediktif dan dukungan keputusan aerasi terintegrasi untuk DO. Salinitas tetap `unavailable`. Model penelitian Montería dan Kaggle tidak digunakan untuk prediksi aplikasi. Seluruh model belum tervalidasi untuk kolam fisik. Ikuti [panduan demonstrasi](ai/demo/README.md) atau [panduan penelitian](ai/forecasting/README.md).

## 13. Dashboard dan Dukungan Keputusan

Dashboard dirancang untuk menampilkan:

- Identitas kolam dan pembacaan kualitas air terbaru.
- Status normal atau abnormal berdasarkan ambang batas yang berlaku.
- Riwayat parameter kualitas air.
- Ketersediaan dan hasil prediksi.
- Peringatan dan rekomendasi penanganan.
- Informasi tindakan dan hasil evaluasinya.
- Informasi status perangkat atau aerator sesuai cakupan implementasi.

Antarmuka harus membedakan secara eksplisit antara **pengukuran aktual**, **prediksi AI**, dan **data simulasi**.

Pengoperasian aerator, jika diimplementasikan, memerlukan otorisasi pengguna. Status perintah seperti `queued`, `accepted`, atau `executed` tidak boleh disamakan dengan keberhasilan fisik apabila hanya dikonfirmasi pada tingkat controller.

## 14. Pengujian dan Validasi

### 14.1 Strategi Pengujian

Pengujian prototipe dilakukan pada beberapa tingkat:

| Tingkat | Fokus |
|---|---|
| Unit testing | Logika validasi dan fungsi individual |
| API testing | Input, respons, status code, dan kontrak endpoint |
| Integration testing | Komunikasi IoT/simulator, backend, database, AI, dan frontend |
| Functional testing | Kesesuaian skenario BPMN dan kebutuhan sistem |
| AI evaluation | Kualitas prediksi per parameter |
| Demonstration testing | Alur operasional prototipe secara menyeluruh |

### 14.2 Pemeriksaan Foundation

Health check backend:

```bash
curl http://localhost:8002/health
```

Pemeriksaan koneksi database:

```bash
curl http://localhost:8002/ready
```

Menjalankan pengujian Python:

```bash
docker compose exec backend pytest -q
```

Pemeriksaan kualitas kode:

```bash
docker compose exec backend ruff check app tests
```

Build frontend:

```bash
docker compose exec frontend npm run build
```

### 14.3 Dokumentasi Hasil Uji

Setiap skenario pengujian pada Deliverable 3 perlu mencatat:

1. Identitas pengujian.
2. Kebutuhan atau proses yang diuji.
3. Kondisi awal dan input.
4. Langkah eksekusi.
5. Hasil yang diharapkan.
6. Hasil aktual.
7. Status lulus atau gagal.
8. Bukti pendukung.

Bukti berupa screenshot, log, data uji, atau keluaran evaluasi disimpan dan dirujuk secara terstruktur pada dokumentasi pengujian.

Hasil pengujian yang belum dilaksanakan tidak boleh dicantumkan sebagai hasil aktual.

## 15. Kolaborasi Pengembangan

### 15.1 Pembagian Tanggung Jawab

| Peran | Tanggung jawab |
|---|---|
| Lead Developer | Arsitektur, konsistensi kontrak, integrasi, dan review teknis |
| Fullstack Developer | Backend, database, serta integrasi dashboard |
| DevOps | Docker, environment, CI, dan dokumentasi deployment |
| UI Designer/Frontend Contributor | Desain dan implementasi antarmuka |
| IoT Contributor | Firmware, sensor/simulator, dan integrasi pengiriman data |
| AI Contributor | Dataset, preprocessing, pelatihan, evaluasi, dan artefak model |

Penugasan aktual dapat disesuaikan dengan komposisi anggota kelompok.

### 15.2 Alur Kontribusi

Pengembangan disarankan menggunakan branch fitur seperti:

```text
feat/monitoring
feat/dashboard
feat/iot
feat/ai
fix/<nama-perbaikan>
docs/<nama-dokumentasi>
```

Setiap perubahan perlu:

1. Memiliki tujuan dan cakupan yang jelas.
2. Mengikuti kontrak REST API dan rancangan Deliverable 2.
3. Menyertakan pengujian yang relevan.
4. Mendokumentasikan perubahan penting.
5. Melalui review sebelum integrasi ke branch utama.

Ketentuan lebih lanjut tersedia dalam `CONTRIBUTING.md`.

### 15.3 Continuous Integration

Workflow GitHub Actions disiapkan untuk menjalankan pemeriksaan dasar backend dan build frontend.

Keberadaan workflow tidak berarti seluruh pengujian integrasi, kualitas AI, atau pengujian perangkat fisik telah otomatis tercakup.

## 16. Keamanan dan Etika Penggunaan

Nitrá dikembangkan dengan mempertimbangkan prinsip:

- Pembatasan akses sesuai peran pengguna.
- Validasi identitas sumber pengukuran.
- Pencatatan perintah yang memengaruhi aktuator.
- Penanganan pembacaan yang hilang, terlambat, atau tidak valid.
- Pemisahan kredensial development dari kredensial deployment.
- Perlindungan data dan artefak yang tidak boleh dibagikan secara publik.

Rekomendasi AI dan sistem peringatan tidak menggantikan pemeriksaan manusia ataupun prosedur keselamatan budidaya.

## 17. Status Pengembangan

| Komponen | Status |
|---|---|
| Struktur repository | Disiapkan |
| Docker Compose development | Digunakan dan diuji lokal |
| FastAPI | Implementasi endpoint bisnis Nitrá |
| Endpoint health dan readiness | Diimplementasikan |
| PostgreSQL container | Dikonfigurasi |
| Alembic foundation | Disiapkan |
| Model data bisnis dan migration awal | Tersedia melalui Alembic |
| 18 endpoint bisnis D2 | 18/18 diimplementasikan. Verifikasi melalui kontrak API |
| Dashboard operasional | Terintegrasi dengan backend untuk demonstrasi |
| IoT dan simulator | Jalur simulasi tersedia. Sensor fisik memerlukan pengujian terpisah |
| Dataset AI | Skenario sintetis dan dataset penelitian historis dipisahkan |
| Training dan evaluasi AI | Model DO, pH, dan temperatur terlatih dan dievaluasi pada skenario sintetis |
| Acceptance backend | Tes otomatis tersedia. Bukti lokal dan CI perlu dicatat |
| Pengujian end-to-end AI/IoT/UI | Alur demonstrasi sintetis tersedia. Catat bukti per skenario |

Status di atas menunjukkan cakupan implementasi, bukan hasil pengujian yang belum dicatat. Prediksi sintetis dan konfirmasi controller perangkat lunak tidak membuktikan akurasi lapangan maupun operasi aerator fisik. Rincian uji: [panduan verifikasi](docs/test-cases/README.md) dan [skenario AI serta demonstrasi](docs/test-cases/ai-demonstration.md).

## 18. Keterbatasan Prototipe

Prototipe Nitrá dapat memiliki keterbatasan terkait:

- Ketersediaan dan kualitas dataset historis.
- Jumlah sensor fisik yang tersedia.
- Representativitas data simulasi.
- Keandalan konektivitas jaringan.
- Kualitas hasil prediksi pada kondisi tambak yang berbeda.
- Verifikasi keadaan fisik aktuator.
- Cakupan pengujian dan generalisasi hasil.

Keterbatasan tersebut akan dijelaskan berdasarkan kondisi implementasi sebenarnya dalam laporan Deliverable 3.

## 19. Referensi dan Dokumen Terkait

**Dokumen akademik utama**

- Deskripsi dan Instruksi Tugas Besar II3120.
- [Laporan Kelompok 07 — Deliverable 2 II3120](https://docs.google.com/document/d/14E-TXfdAcyoOgPL4SLhZF3VRJp9AMi1FDpPXFU4XVxw/edit).
- [Presentasi Kelompok 07 — Deliverable 2 II3120](https://docs.google.com/presentation/d/1z3TbNYxM1gxEUkwQMWq-FRt2w1nTAI5Qvhamllf5gi8/edit).
- Daftar pustaka penelitian yang digunakan pada laporan Deliverable 2.

**Dokumentasi teknis**

- [Docker Documentation](https://docs.docker.com/)
- [FastAPI Documentation](https://fastapi.tiangolo.com/)
- [PostgreSQL Documentation](https://www.postgresql.org/docs/)
- [React Documentation](https://react.dev/)
- [scikit-learn Documentation](https://scikit-learn.org/stable/)

## 20. Kepemilikan dan Penggunaan

Repository ini dikembangkan oleh **Kelompok 07** untuk keperluan akademik mata kuliah II3120 di Institut Teknologi Bandung.

Repository saat ini bersifat privat. Izin penggunaan, redistribusi, dan lisensi kode perlu mengikuti keputusan tim serta ketentuan akademik yang berlaku. Belum ada lisensi open-source yang ditetapkan melalui dokumen ini.

---

**Nitrá — Monitoring, Prediction, and Decision Support for Aquaculture Water Quality.**
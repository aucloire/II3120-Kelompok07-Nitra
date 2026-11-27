
# Nitrá
### Prototipe Layanan Pemantauan dan Prediksi Kualitas Air Budidaya Berbasis Internet of Things dan Artificial Intelligence

**Tugas Besar II3120 — Layanan Sistem dan Teknologi Informasi**  
**Kelompok 07 — Institut Teknologi Bandung**  
**Nitrá — Prototype and Testing | 2026** <br>
**Anggota Kelompok:**
| Nama Lengkap | NIM |
| :--- | :---: |
| Keira Amelie Hanayesha | 18224003 |
| Keisha Daffa Aryani | 18224009 |
| Aldyto Rafif Abhinaya | 18224043 |
| Ellaine Juvina | 18224071 |
| Stephanie Mae | 18224117 |
| Firanti Naulia Fasya | 18224119 |

---

## Abstrak

Nitrá merupakan rancangan layanan digital untuk mendukung pengelolaan kualitas air pada kegiatan budidaya ikan dan udang di kolam atau tambak melalui integrasi teknologi **Internet of Things (IoT)** dan **Artificial Intelligence (AI)**.

Sistem ini dirancang untuk mengakuisisi, menyimpan, memvalidasi, memantau, dan menganalisis empat parameter kualitas air utama, yaitu **dissolved oxygen (DO), pH, temperatur, dan salinitas**. Selain menilai kondisi aktual berdasarkan ambang batas yang dapat dikonfigurasi, Nitrá dirancang untuk menghasilkan prediksi setiap parameter secara independen, menampilkan peringatan, memberikan rekomendasi berbasis aturan, dan mendukung pencatatan tindakan penanganan oleh pengelola.

Nitrá menerapkan prinsip *human-in-the-loop*, yaitu keputusan operasional tetap berada pada pengguna yang berwenang. Prediksi dan rekomendasi merupakan informasi pendukung pengambilan keputusan, bukan dasar untuk mengaktifkan peralatan tambak secara otomatis.

Repositori ini mendokumentasikan pengembangan dan pengujian prototipe Nitrá pada mata kuliah II3120. Implementasi mengacu pada model proses bisnis, spesifikasi layanan SOAML, kontrak REST API, dan ruang lingkup prototipe dalam Laporan Tugas Besar II3120. Laporan tersebut mengintegrasikan analisis kebutuhan, perancangan layanan, implementasi, dan pengujian. Prototipe mencakup demonstrasi AI berbasis data sintetis serta lingkungan integrasi IoT yang terpisah. Deployment berbasis cloud merupakan pengembangan tambahan untuk memperluas aksesibilitas demonstrasi, bukan persyaratan utama tugas besar.

**Panduan penggunaan:**

- [Arsitektur dan integrasi sistem](docs/architecture.md), [kontrak API](docs/api-contract/README.md), dan [keamanan akses](docs/security.md).
- [Panduan frontend dan pengoperasian dashboard](frontend/README.md).
- [Demonstrasi aplikasi dengan AI dan data sintetis](ai/demo/README.md), termasuk [konfigurasi prototipe hosted](ai/demo/README.md#hosted-prototype).
- [Migrasi dan administrasi basis data](backend/migrations/README.md).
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
3. Mengintegrasikan model AI untuk memprediksi DO, pH, dan temperatur secara independen dalam domain demonstrasi sintetis. Kontrak layanan tetap mengakomodasi status salinitas sebagai parameter di luar cakupan prediksi prototipe.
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

Fitur berikut diwujudkan sesuai ruang lingkup prototipe akademis:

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

Demonstrasi dibagi menjadi dua lingkungan agar kontribusi teknologi dapat dinilai sesuai karakteristik masing-masing.

| Aspek | P001 — Demonstrasi AI | P-HYBRID — Integrasi IoT |
|---|---|---|
| DO | Sintetis dari `SIM-DEMO-001` | Sintetis dari `SIM-DO-001` |
| pH dan temperatur | Sintetis dari `SIM-DEMO-001` | Kanal yang dikhususkan bagi `SEN-HYBRID-001` |
| Salinitas | Di luar cakupan pengukuran demonstrasi | Di luar cakupan pengukuran fisik |
| Prediksi | Random Forest per parameter, horizon 60 menit | Di luar cakupan dashboard hybrid |
| Aerator | Controller perangkat lunak dengan otorisasi manusia | Di luar cakupan integrasi |

P001 menyediakan masukan yang terkendali dan dapat direproduksi untuk mengevaluasi integrasi AI, peringatan, rekomendasi, penugasan, dan evaluasi penanganan. P-HYBRID memisahkan identitas sensor, proses akuisisi, serta verifikasi kalibrasi dari domain pelatihan model sintetis. Dengan demikian, data fisik tidak diperlakukan sebagai masukan model yang memiliki karakteristik identik dengan data sintetis. Implementasi IoT mencakup rancangan rangkaian, firmware referensi, antarmuka akuisisi, dan pengujian integrasi perangkat lunak. Verifikasi pengukuran fisik merupakan kegiatan tersendiri dalam lingkungan uji terawasi.

## 4. Landasan Perancangan

Implementasi Nitrá mengacu pada analisis kebutuhan dan artefak perancangan dalam Laporan Tugas Besar II3120. Empat aspek berikut menjadi dasar keterlacakan implementasi.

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

Antarmuka layanan mengikuti spesifikasi REST API pada bagian perancangan layanan dalam Laporan Tugas Besar II3120 dengan prefiks:

`/api/v1`

### 4.4 Ketertelusuran Kebutuhan

Setiap fitur dan skenario pengujian dapat ditelusuri ke kebutuhan fungsional dan nonfungsional dalam Laporan Tugas Besar II3120. Identitas kebutuhan pada matriks pengujian dipertahankan untuk menjaga keterlacakan terhadap rancangan layanan.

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

Pipeline pelatihan model AI dijalankan secara terpisah dari proses permintaan dashboard. Model Random Forest terlatih diintegrasikan melalui artefak lokal pada lingkungan pengembangan atau representasi struktur pohon JSON pada lingkungan hosted. Pembacaan prediksi melalui GET mengambil hasil yang telah disimpan.

#### Lingkungan implementasi

| Lapisan | Lokal | Hosted (pengembangan tambahan) |
|---|---|---|
| Frontend | React/Vite melalui Docker Compose | Cloudflare Pages |
| Backend | FastAPI melalui Docker Compose | FastAPI pada Vercel |
| Basis data | PostgreSQL lokal | PostgreSQL pada Neon |
| Telemetri sintetis | Worker pengembangan | Penerbit internal berdasarkan permintaan terautentikasi |
| Inferensi AI | Model lokal tepercaya | Evaluator Random Forest JSON pada backend |
| Controller aerator | Worker perangkat lunak | Pemrosesan internal terhadap perintah terotorisasi |

Pada lingkungan hosted, browser aktif memicu `POST /api/v1/demo/tick`. Backend mengelola status skenario bersama, menerbitkan observasi sesuai interval nominal lima menit, mengevaluasi prediksi yang memenuhi kriteria, dan memproses perintah aerator yang telah diotorisasi. Penguncian transaksi PostgreSQL mengendalikan publikasi konkuren. Pembaruan dibatasi hingga 12 observasi per permintaan ketika terdapat interval yang terlewat. Prototipe tidak bergantung pada worker kontinu atau nilai tiruan di frontend. Tanpa permintaan aktif, telemetri tidak bergerak secara kontinu.

Rincian struktur modul dan batas integrasi dijelaskan pada [dokumentasi arsitektur](docs/architecture.md).

### 5.2 Prinsip Arsitektur

Nitrá menerapkan prinsip berikut:

- **Separation of concerns:** akuisisi, penilaian, prediksi, dan pengambilan tindakan memiliki tanggung jawab berbeda.
- **API contract first:** antarmuka komponen mengikuti spesifikasi dalam Laporan Tugas Besar II3120.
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
| Testing | pytest, HTTPX, Ruff, Node test runner | Pengujian backend, frontend, dan pemeriksaan kode |
| Hosted deployment (tambahan) | Cloudflare Pages, Vercel, Neon | Akses demonstrasi berbasis HTTPS dan basis data terkelola |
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
│   ├── demo/                 # Pelatihan, ekspor model, dan demonstrasi
│   ├── forecasting/          # Penelitian historis terpisah
│   │   └── tests/
│   └── artifacts/            # Artefak pelatihan lokal
├── backend/
│   ├── app/
│   │   ├── api/
│   │   │   └── v1/
│   │   ├── core/
│   │   ├── demo_models/       # Tiga ekspor JSON model terlatih
│   │   ├── models/
│   │   ├── schemas/
│   │   ├── services/
│   │   ├── scripts/
│   │   ├── db.py
│   │   └── main.py
│   ├── migrations/
│   ├── tests/
│   ├── Dockerfile
│   ├── requirements.txt
│   └── alembic.ini
├── frontend/
│   ├── README.md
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

**Keterangan:** struktur di atas menampilkan modul utama implementasi. Artefak pelatihan dan data mentah berada di lingkungan lokal, sedangkan tiga representasi JSON model terlatih merupakan aset deployment yang tercatat dalam repositori.

## 8. Instalasi dan Konfigurasi Lokal

### 8.1 Prasyarat

Pengembang memerlukan:

- Git dan akses ke repository GitHub privat.
- Docker Engine atau Docker Desktop.
- Docker Compose v2.
- Code editor, misalnya Visual Studio Code.
- Koneksi internet untuk mengunduh image Docker dan dependency.

Python serta Node.js dapat dijalankan melalui kontainer. Instalasi langsung di komputer pengembang bersifat opsional untuk alur kerja tertentu.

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

Gunakan kata sandi lokal yang berbeda dari nilai contoh dan isi `NITRA_JWT_SECRET` dengan nilai acak yang kuat. Buat akun manager/operator setelah migrasi sesuai [panduan keamanan](docs/security.md). Berkas `.env` dan `.env.cloud` bersifat privat dan tidak dimasukkan ke Git.

Dalam Docker Compose, backend memperoleh alamat database internal dengan hostname `db` dan port `5432`. Alamat `localhost:5434` digunakan oleh aplikasi atau database client yang berjalan langsung di komputer host.

### 8.4 Menjalankan Aplikasi

```bash
docker compose up -d --build db backend
docker compose exec backend python -m alembic upgrade head
docker compose exec backend python -m app.scripts.seed_demo
docker compose exec backend python -m app.scripts.create_user --username nitra-manager --role manager
docker compose exec backend python -m app.scripts.create_user --username nitra-operator --role operator
docker compose up -d frontend
```

Perintah tersebut menyiapkan layanan lokal dan registrasi awal P001. Untuk demonstrasi AI lengkap, gunakan [panduan model dan worker lokal](ai/demo/README.md). Alternatifnya, jalankan [verifikasi hosted secara lokal](ai/demo/README.md#local-hosted-verification) melalui proyek Compose dan basis data terisolasi. Jangan menggabungkan kedua mekanisme penerbitan pada riwayat yang sama.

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

### 8.6 Akses demonstrasi hosted

Lingkungan hosted memanfaatkan proyek Cloudflare Pages, Vercel, dan Neon yang telah disiapkan untuk demonstrasi. Akses menggunakan alamat frontend resmi yang dibagikan kepada pengguna berwenang. Akun manager dan operator mengakses dashboard pada `/`, sedangkan akun yang diberi izin presenter membuka `/demo-control` secara langsung. Presenter merupakan izin tambahan berbasis ID akun, bukan peran bisnis ketiga.

Pengguna tidak perlu menjalankan worker lokal untuk menggunakan demonstrasi hosted. Pengaturan model, skenario, dan basis data dijelaskan pada [panduan hosted](ai/demo/README.md#hosted-prototype), [panduan frontend](frontend/README.md), dan [panduan migrasi](backend/migrations/README.md). Kredensial akses tidak dicantumkan dalam repositori.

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

**Status skema:** Alembic mengelola model bisnis, prediksi, aerator, akun, bukti pengukuran, serta status simulasi persisten. Revisi `af873f954cd2` menambahkan tabel `hosted_demo_state`. Jalankan `docker compose exec backend python -m alembic upgrade head` pada basis data yang dituju dan periksa dengan `alembic check`. Basis data hosted menggunakan `nitra_demo_release` dan prosedur inisialisasi tersendiri yang menghasilkan 2.016 kelompok pembacaan P001 atau 6.048 pengukuran sintetis. Koneksi langsung digunakan untuk administrasi dan koneksi pooled untuk runtime. Lihat [panduan migrasi](backend/migrations/README.md).

### 9.4 Database untuk Collaborator

Setiap pengembang secara default menjalankan PostgreSQL lokal sendiri melalui Docker Compose.

Keseragaman struktur database dipertahankan melalui migration yang dibagikan dalam repository, bukan melalui penggunaan satu database di laptop Lead Developer.

Environment integrasi dengan database bersama dapat disiapkan secara terpisah setelah kebutuhan pengujian antarkomponen ditentukan.

## 10. Kontrak REST API

Seluruh endpoint bisnis mengikuti prefix `/api/v1`.

Daftar 18 endpoint bisnis berdasarkan kontrak layanan dalam Laporan Tugas Besar II3120:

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

**Status implementasi API:** seluruh 18 operasi bisnis di atas tersedia. Autentikasi, pengelolaan pengguna, notifikasi, serta tiga antarmuka pendukung `POST /api/v1/demo/tick`, `GET /api/v1/demo/control`, dan `PATCH /api/v1/demo/control` berada di luar jumlah operasi bisnis awal. Prediksi demonstrasi berasal dari model sintetis terlatih dan perintah aerator diproses oleh controller perangkat lunak. Rincian otorisasi dan batas pengambilan riwayat dijelaskan pada [kontrak API](docs/api-contract/README.md).

Endpoint teknis `/health` dan `/ready` disediakan untuk pemeriksaan aplikasi dan koneksi database. Lihat [`docs/security.md`](docs/security.md) untuk konfigurasi akun dan JWT.

### 10.1 Konvensi Data

- Payload menggunakan JSON.
- Field menggunakan gaya `camelCase`.
- Timestamp mengikuti ISO 8601 dengan informasi zona waktu.
- Pengukuran menyertakan identitas kolam, parameter, nilai, satuan, waktu, dan asal data.
- Data tidak valid atau tidak tersedia tidak boleh diperlakukan otomatis sebagai kondisi aman.
- Endpoint pembacaan prediksi menggunakan hasil yang telah diproses dan disimpan. Pemanggilan GET tidak menjalankan pelatihan atau inferensi ulang.

## 11. Modul IoT

### 11.1 Parameter Pengukuran

| Parameter | Kode | Satuan |
|---|---|---|
| Dissolved Oxygen | `DO` | mg/L |
| Derajat keasaman | `PH` | Tidak berdimensi |
| Temperatur | `TEMPERATURE` | °C |
| Salinitas | `SALINITY` | ppt |

### 11.2 Lingkungan integrasi perangkat

Prototipe menyediakan rancangan integrasi ESP32 untuk kanal pH dan temperatur, simulasi ESP32 melalui Wokwi, serta pengirim telemetri sintetis untuk pengujian REST API. P-HYBRID mempertahankan identitas `SEN-HYBRID-001` untuk kanal fisik dan `SIM-DO-001` untuk DO sintetis. Pada lingkungan lokal, DO dapat dipublikasikan melalui replay dataset sintetis. Pada lingkungan hosted, DO dihasilkan oleh penerbit internal yang independen dari kanal fisik.

Rancangan perangkat menggunakan ADS1115, modul pengondisi pH PH-4502C, elektroda E-201C, dan sensor temperatur DS18B20. Firmware referensi dibatasi pada pengoperasian melalui jaringan lokal privat. Validasi fisik mengikuti prosedur kalibrasi dan penerimaan perangkat secara terpisah. Integrasi langsung melalui HTTPS publik berada di luar cakupan firmware saat ini. Lihat [panduan IoT](iot/README.md) dan [protokol pengujian perangkat](iot/esp32/physical/TESTING.md).

### 11.3 Ketertelusuran Data

Setiap pengukuran harus mempertahankan informasi asal data, misalnya `iot`, `manual`, atau `simulation`, sesuai kontrak yang disepakati.

Apabila satu perangkat hanya mengukur sebagian parameter secara fisik, data simulasi untuk parameter lainnya tidak boleh diklaim sebagai hasil pembacaan sensor yang sama.

## 12. Modul Artificial Intelligence

### 12.1 Tujuan Prediksi

Modul AI mengimplementasikan model *Random Forest Regressor* independen untuk DO, pH, dan temperatur pada P001. Masing-masing model menggunakan 12 observasi valid dengan interval nominal lima menit untuk menghasilkan prediksi 60 menit setelah observasi terakhir. Model menghasilkan perubahan nilai dari kondisi terakhir berdasarkan fitur lag dan statistik riwayat. Salinitas berada di luar cakupan pelatihan dan prediksi prototipe.

Dataset historis Montería dan Kaggle digunakan untuk penelitian dan evaluasi metodologis terpisah. Hasil penelitian historis bukan sumber model aplikasi. Model aplikasi dilatih pada lintasan sintetis dengan sumber dan satuan yang konsisten.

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

Data mentah, lintasan pelatihan, berkas joblib, dan keluaran penelitian disimpan secara lokal. Tiga representasi JSON model terlatih pada `backend/app/demo_models/` merupakan pengecualian yang disengaja untuk mendukung inferensi hosted tanpa dependensi scikit-learn pada runtime backend.

Uji kesetaraan numerik ekspor mencakup 4.246 masukan DO, 4.284 masukan pH, dan 4.206 masukan temperatur. Seluruh 12.736 masukan menghasilkan galat absolut maksimum perubahan prediksi sebesar 0,0 terhadap evaluator model asal. Hasil tersebut menunjukkan kesetaraan numerik pada masukan yang diuji, bukan akurasi terhadap kondisi kolam fisik. Evaluasi MAE dan RMSE model sintetis tetap dicatat secara terpisah.

Peringatan prediktif dan dukungan keputusan terintegrasi untuk DO. Prediksi berada dalam domain sintetis, sementara pengambilan keputusan budidaya fisik memerlukan validasi tersendiri. Lihat [panduan demonstrasi](ai/demo/README.md), [ringkasan AI](ai/README.md), dan [hasil penelitian](ai/forecasting/RESULTS.md).

## 13. Dashboard dan Dukungan Keputusan

Dashboard yang terintegrasi dengan backend menyajikan:

- Identitas kolam dan pembacaan kualitas air terbaru.
- Status normal atau abnormal berdasarkan ambang batas yang berlaku.
- Riwayat parameter kualitas air.
- Ketersediaan dan hasil prediksi.
- Peringatan dan rekomendasi penanganan.
- Informasi tindakan dan hasil evaluasinya.
- Informasi status perangkat atau aerator sesuai cakupan implementasi.

Antarmuka harus membedakan secara eksplisit antara **pengukuran aktual**, **prediksi AI**, dan **data simulasi**.

Manager mengelola ambang batas, konteks kolam, penugasan, dan undangan akun. Operator melaksanakan penugasan sesuai otorisasinya. Kedua peran dapat mengajukan perintah aerator yang terotorisasi pada lingkungan yang mendukungnya. Controller perangkat lunak mengelola status `queued`, `dispatched`, dan `executed` dengan `physicalStateVerified=false`. Pemulihan kondisi sintetis dipilih secara independen dan tidak menunjukkan pengaruh aerator terhadap kolam fisik.

Pada P001 hosted, riwayat dapat ditinjau melalui rentang 6 jam, 24 jam, dan 7 hari. Mekanisme polling mempertimbangkan visibilitas halaman, kegagalan sementara, dan waktu pembaruan berikutnya. Grafik memisahkan segmen data sintetis ketika interval pengukuran terputus. Presenter yang diizinkan dapat memilih skenario melalui `/demo-control`. Lihat [panduan frontend](frontend/README.md).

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

Setiap skenario pengujian pada bagian implementasi dan pengujian Laporan Tugas Besar II3120 mencatat:

1. Identitas pengujian.
2. Kebutuhan atau proses yang diuji.
3. Kondisi awal dan input.
4. Langkah eksekusi.
5. Hasil yang diharapkan.
6. Hasil aktual.
7. Status lulus atau gagal.
8. Bukti pendukung.

Bukti berupa screenshot, log, data uji, atau keluaran evaluasi disimpan dan dirujuk secara terstruktur pada dokumentasi pengujian.

Hasil pengujian dicatat sesuai revisi sumber, lingkungan, waktu pelaksanaan, dan bukti yang tersedia. Kasus pengujian bisnis awal tetap relevan karena kontrak layanan dipertahankan. Verifikasi mekanisme hosted melengkapi kasus tersebut tanpa menggantikannya.

Pada revisi implementasi `f62ebc3fda06d86c70162bf31737c6dcbcc4e817`, [GitHub Actions run 45964022786](https://github.com/aucloire/II3120-Kelompok07-Nitra/actions/runs/45964022786) melaporkan keberhasilan enam pekerjaan CI yang mencakup backend, migrasi dan penerimaan PostgreSQL, frontend, AI, simulator IoT, serta integrasi HTTP IoT. Bukti lokal, hasil CI, pengujian browser, dan verifikasi perangkat fisik merupakan rekaman yang terpisah. Rincian dan riwayat bukti tersedia pada [indeks verifikasi](docs/test-cases/README.md).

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
2. Mengikuti kontrak REST API dan rancangan dalam Laporan Tugas Besar II3120.
3. Menyertakan pengujian yang relevan.
4. Mendokumentasikan perubahan penting.
5. Melalui review sebelum integrasi ke branch utama.

Ketentuan lebih lanjut tersedia dalam `CONTRIBUTING.md`.

### 15.3 Continuous Integration

Workflow GitHub Actions menjalankan pemeriksaan backend, migrasi dan penerimaan PostgreSQL terisolasi, pengujian konkurensi hosted, pengujian dan build frontend, pengujian AI, simulator IoT, serta integrasi HTTP IoT.

Keberadaan workflow tidak berarti seluruh pengujian integrasi, kualitas AI, atau pengujian perangkat fisik telah otomatis tercakup.

## 16. Keamanan dan Etika Penggunaan

Nitrá dikembangkan dengan mempertimbangkan prinsip:

- Pembatasan akses melalui JWT, peran manager/operator, dan izin tambahan presenter berbasis ID akun.
- Validasi identitas sumber pengukuran.
- Pencatatan perintah yang memengaruhi aktuator.
- Penanganan pembacaan yang hilang, terlambat, atau tidak valid.
- Pemisahan kredensial development dari kredensial deployment.
- Perlindungan data dan artefak yang tidak boleh dibagikan secara publik.

Rekomendasi AI dan sistem peringatan tidak menggantikan pemeriksaan manusia ataupun prosedur keselamatan budidaya.

## 17. Status Pengembangan

| Komponen | Status |
|---|---|
| Layanan bisnis | 18 operasi REST API sesuai kontrak laporan |
| Backend dan basis data | FastAPI, PostgreSQL, SQLAlchemy, Alembic, health dan readiness |
| Dashboard | Monitoring, riwayat, prediksi, notifikasi, penugasan, dan evaluasi penanganan |
| Autentikasi | JWT, manager/operator, dan izin presenter |
| Integrasi IoT | Firmware referensi pH dan temperatur, Wokwi, simulator HTTP, serta jalur ingest terotorisasi |
| AI | Tiga model Random Forest untuk domain sintetis dan penelitian historis terpisah |
| Aerator | Controller perangkat lunak dengan otorisasi pengguna dan pencatatan status |
| Verifikasi | Enam pekerjaan CI pada revisi implementasi tercatat berhasil, dengan bukti per skenario pada indeks pengujian |
| Deployment tambahan | Frontend Cloudflare Pages, backend Vercel, dan basis data Neon. Keberhasilan deployment dilaporkan oleh pengembang |

Status tersebut menunjukkan cakupan implementasi dan bukti verifikasi yang tersedia. Pengujian sintetis, penerimaan perangkat fisik, dan akurasi lapangan merupakan kategori verifikasi yang berbeda. Rincian uji tersedia pada [panduan verifikasi](docs/test-cases/README.md) dan [skenario AI serta demonstrasi](docs/test-cases/ai-demonstration.md).

## 18. Keterbatasan Prototipe

Ruang lingkup prototipe dibatasi sesuai tujuan pembuktian integrasi layanan dan kontribusi teknologi pada lingkungan akademis.

- Inferensi AI dibatasi pada domain data sintetis dengan horizon 60 menit. Penelitian historis menyediakan evaluasi metodologis, sedangkan validasi pada kolam fisik merupakan kegiatan pengembangan tersendiri.
- Integrasi IoT mencakup kanal pH dan temperatur melalui rancangan firmware dan antarmuka akuisisi. Pengukuran DO disediakan secara sintetis, sedangkan salinitas berada di luar cakupan pengukuran demonstrasi.
- Pemrosesan aerator direpresentasikan melalui controller perangkat lunak dan keputusan manusia. Verifikasi aktuasi serta pengukuran dampak fisik berada di luar cakupan.
- Lingkungan hosted merupakan sarana demonstrasi berbasis permintaan. Pemantauan kontinu tanpa pengguna aktif, jaminan ketersediaan, pengelolaan identitas berskala besar, dan validasi operasional lapangan berada di luar ruang lingkup prototipe.

Batasan tersebut menjadi dasar interpretasi hasil pengujian dan arah pengembangan berikutnya dalam Laporan Tugas Besar II3120.

## 19. Referensi dan Dokumen Terkait

**Dokumen akademik utama**

- Deskripsi dan Instruksi Tugas Besar II3120.
- Laporan Tugas Besar II3120 Kelompok 07, yang mencakup analisis kebutuhan, perancangan layanan, implementasi prototipe, dan pengujian.
- Presentasi Tugas Besar II3120 Kelompok 07.
- Daftar pustaka penelitian pada laporan tugas besar.

Dokumen [rancangan layanan](https://docs.google.com/document/d/14E-TXfdAcyoOgPL4SLhZF3VRJp9AMi1FDpPXFU4XVxw/edit) dan [presentasi rancangan](https://docs.google.com/presentation/d/1z3TbNYxM1gxEUkwQMWq-FRt2w1nTAI5Qvhamllf5gi8/edit) merupakan rujukan perancangan sebelumnya. Gunakan laporan dan presentasi akhir yang dihimpun oleh kelompok sebagai rujukan akademis utama.

**Dokumentasi teknis**

- [Docker Documentation](https://docs.docker.com/)
- [FastAPI Documentation](https://fastapi.tiangolo.com/)
- [PostgreSQL Documentation](https://www.postgresql.org/docs/)
- [React Documentation](https://react.dev/)
- [scikit-learn Documentation](https://scikit-learn.org/stable/)

## 20. Kepemilikan dan Penggunaan

Repository Nitrá dikembangkan oleh Kelompok 07 dalam rangka pemenuhan Tugas Besar mata kuliah II3120 — Layanan Sistem dan Teknologi Informasi di Institut Teknologi Bandung.

Repository ini tersedia secara publik sebagai bagian dari dokumentasi akademik untuk mendukung transparansi implementasi, ketertelusuran hasil pengembangan, serta reproduksibilitas pengujian prototipe yang dipaparkan dalam Laporan Tugas Besar II3120.

Seluruh implementasi dan dokumentasi dikembangkan untuk kepentingan akademik. Penggunaan, modifikasi, dan redistribusi kode sumber di luar kepentingan tersebut mengikuti ketentuan lisensi yang berlaku serta persetujuan pihak pengembang.

Nitrá merupakan prototipe akademik yang tidak ditujukan untuk penggunaan operasional komersial maupun pengambilan keputusan budidaya secara langsung.

---

**Nitrá — Monitoring, Prediction, and Decision Support for Aquaculture Water Quality.**
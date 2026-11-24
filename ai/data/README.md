# Nitrá — Dataset & Preprocessing

`source-manifest.csv` disimpan di Git sebagai daftar sumber **tanpa data mentah**. Tambah satu baris per dataset yang telah diperiksa; jangan mengklaim lisensi atau akses yang belum diverifikasi.

## Schema kanonis usulan untuk keluaran preprocessing

- `pond_id`: identitas kolam atau unit pemeliharaan (tidak boleh disatukan tanpa penjelasan).
- `recorded_at`: waktu pengukuran ISO 8601 dengan timezone/offset; urut kronologis per kolam.
- `DO`: mg/L; `PH`: tanpa unit; `TEMPERATURE`: derajat Celsius; `SALINITY`: ppt.
- Nilai yang tidak ada disimpan sebagai missing, **bukan** nol dan bukan nilai interpolasi tanpa catatan.
- Boleh memuat sebagian parameter; tidak perlu membuang parameter yang layak hanya karena parameter lain tidak tersedia.

Kolom sumber bisa berbeda. Script preprocessing anggota wajib membuat pemetaan kolom, konversi unit yang tercatat, deduplikasi, pemisahan per kolam, dan laporan missingness. Untuk data real, simpan metadata asal fisik/simulasi secara eksplisit.

Raw/processed dataset di folder ini diabaikan `.gitignore`; yang dilacak hanya `.gitkeep`, `README.md`, dan `source-manifest.csv`. Jangan menyimpan kredensial atau dataset berlisensi terbatas di repository.

# Nitrá — Evaluation

Wajib laporkan per parameter: sumber dataset, ukuran train/validation/test, rentang timestamp, horizon (menit), MAE, RMSE, baseline persistence MAE/RMSE, satuan metrik, dan keputusan model usable/unavailable.

Gunakan split berbasis waktu; jangan memakai random shuffle untuk deret waktu. Bandingkan prediksi dengan ground truth pada timestamp target. Laporkan ketidaklengkapan dataset, gap interval, representativitas kolam dan keterbatasan generalisasi.

Jika ada klaim early warning prediktif, tambahkan metrik peringatan (misal precision/recall, false alarms dan lead time) yang terdefinisi. Jangan menampilkan grafik atau angka metrik yang belum dihasilkan dari eksperimen.

# Nitrá — ESP32 (opsional)

Integrasikan hanya setelah simulator dan backend ingestion teruji. Firmware yang benar-benar membaca sensor fisik harus mengirim `sourceType=iot` dengan `deviceId` terdaftar (contoh seed: `SEN-001`), bukan `sourceIdentifier`.

Dokumentasikan jenis sensor, pin, koneksi, protokol, kalibrasi, timestamp, Wi-Fi, serta status setiap parameter yang benar-benar diukur. Parameter yang tidak memiliki sensor nyata **jangan** disamarkan sebagai pembacaan fisik.

Wokwi/ESP32 simulasi bukan pengukuran sensor fisik; sertakan label sumber sesuai jenis data. Backend development hanya bind ke localhost dan tidak dapat diakses oleh ESP32 di jaringan lain tanpa penyiapan konektivitas dan keamanan yang sesuai. Jangan mengekspos API/key mentah ke internet.

Aerator Control saat ini hanya mengantre command; tidak ada acknowledgement controller atau bukti motor menyala. Jangan membangun aktuasi otomatis berdasarkan hasil AI.

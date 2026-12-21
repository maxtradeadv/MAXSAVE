# Uji mesh desktop pada tiga perangkat

Gunakan commit yang sama, lingkungan Python dengan dependensi proyek, dan
akun OS uji terpisah. Biarkan direktori produksi, wallet dan layanan iMac
berjalan seperti biasa. Jangan menyalin kunci atau mengganti checkpoint
pada instalasi aktif. Uji saat perangkat terhubung ke daya dan diawasi.

| Perangkat | Interpreter dan paket resmi | Skenario |
|---|---|---|
| iMac Intel | Python x86_64, maxsave-engine-macos-x64.zip | Uji ulang dari cache, periksa status audit dan beban |
| Windows x64 | Python AMD64, maxsave-engine-windows-x64.zip | Jurnal kosong, lalu ulangi dengan cache |
| MacBook | Python x86_64, maxsave-engine-macos-x64.zip | Uji dari jaringan kedua dan ulangi setelah koneksi pulih |

Paket native arm64 belum tersedia. Jika preflight mengembalikan platform
null, jangan paksa instalasi. Pengujian Python di CI tidak membuktikan
kompatibilitas binary dengan Catalina atau perangkat Apple Silicon.

## Persiapan tanpa jaringan

Letakkan ZIP resmi di Downloads akun uji. Siapkan seeds.json privat dengan
alamat dari dua operator komunitas independen jika tersedia. Ganti contoh
dengan hostname HTTPS yang benar. Jangan gunakan endpoint resmi.

```json
["https://a.example/api/v2/", "https://b.example/api/v2/"]
```

Aktifkan lingkungan Python proyek. Jalankan dari root repo pada macOS
atau Windows. Pemeriksaan tidak mengunduh atau menjalankan engine.

```sh
python -B scripts/mesh_field.py --seeds seeds.json
```

Pastikan signed_zip bernilai true dan configured_https_hosts positif.
Jumlah hostname tidak membuktikan keragaman operator. network_tested tetap
false. Bila local_checkpoint bernilai true, startup dapat memakai checkpoint
lokal tanpa transfer. Untuk membandingkan transfer checkpoint, gunakan
[fixture POSIX terisolasi](OFFLINE_RECOVERY.md) pada mesin yang didukung.
Jangan hapus data untuk memaksa cache kosong.

## Satu sesi per log

Perintah berikut benar-benar memulai mining CPU satu thread. Gunakan shell
macOS atau **cmd.exe** Windows agar pengalihan stdout mempertahankan UTF-8.
Ganti ALAMAT_PUBLIK dengan alamat mining publik sendiri. Gunakan nama
berkas baru setiap kali. Simpan log mentah di luar repo dan jangan bagikan.

```sh
python -X utf8 -u -B scripts/mesh_miner.py --peer-seeds seeds.json --mine ALAMAT_PUBLIK --mesh-metrics --recover-release --light > trial.log 2>&1
```

Pantau dari terminal kedua dengan `tail -f trial.log` atau PowerShell
`Get-Content trial.log -Encoding UTF8 -Wait`. Hentikan dengan Ctrl+C di
terminal miner jika ada kegagalan audit, panas berlebih atau selesai.
Untuk mode standar, hilangkan --light bila memori memadai. Saat simulasi
putus jaringan, putuskan hanya koneksi klien uji. Jangan matikan relay
publik. Untuk membuktikan operasi tanpa layanan resmi, batasi jaringan uji
ke relay komunitas dan catat kebijakan jaringan secara terpisah.

```sh
python -B scripts/mesh_field.py --log trial.log
```

Catat perangkat, mode, versi, cache awal, jaringan dan ringkasan JSON.
Ulangi tiga kali per kondisi. first_batch_s diukur sejak launcher mulai
menghitung waktu internal. Catat juga sesi gagal atau timeout secara
terpisah. audit_before_batch hanya menandai awal audit. audit_match_height
null berarti belum ada penanda kecocokan. Jika audit_failed true, hentikan
percobaan dan periksa data lokal. Ringkasan berasal dari log dan tidak
menggantikan validasi ledger. Jangan menganggap satu peer sebagai kuorum.

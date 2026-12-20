# Beban jaringan miner desktop

Uji secara lokal dengan sesi terpisah, wallet dan jumlah thread yang sama.
Hentikan sesi pertama sebelum memulai sesi kedua.

```sh
.venv/bin/python scripts/profile_miner.py --mine ALAMAT_PUBLIK --threads 1
.venv/bin/python scripts/profile_miner.py --mine ALAMAT_PUBLIK --threads 1 --hemat
```

Bandingkan hash efektif dan durasi sync setelah pemanasan. Opsi hemat hanya
berlaku pada profiler desktop. Jalur biasa, browser, relay dan aturan konsensus
tetap sama. Status dari dua sumber hanya dapat menunda pembacaan halaman kosong.
Miner tetap harus memvalidasi setiap blok. Pemeriksaan lengkap terjadi saat
perubahan terdeteksi dan paling lambat pada polling setelah 60 detik sejak
pemeriksaan penuh terakhir. Relay yang menyembunyikan perubahan dengan nomor
sequence yang sama dapat menunda deteksi sampai pemeriksaan penuh berikutnya.
Saat kedua relay siap, pembacaan mempool bergantian. Transaksi yang hanya ada
di satu relay bisa menunggu sekitar 20 detik ditambah latensi. Pengiriman
blok dan antrean persisten tetap berjalan melalui jalur biasa.

## Proyeksi offline

```sh
python3 scripts/project_miner_load.py --miners 1000 100000 1000000 5000000
python3 scripts/project_miner_load.py --miners 1000000 --full 2 --restarts 1
```

CSV berisi rata-rata request per detik, menit, jam dan hari. Asumsi per miner
desktop aktif dengan Coin di bawah kapasitas dan backup tersinkronisasi:

- 12 polling per menit, masing-masing 5 request penuh atau 2 status ringan.
  --full menghitung jumlah polling penuh termasuk perubahan tip. Tiap halaman
  lanjutan menambah trafik di luar model. Latensi bisa menurunkan jumlah polling.
- 6 pemeriksaan mempool per menit, masing-masing 2 sumber atau 1 bergantian.
- 1 daftar peer backup per menit. Direktori mobile dan GitHub masing-masing
  per menit di mode standar. Mode hemat menyimpan hasil dalam cache lokal lintas sesi
  selama 1 jam dan 24 jam ditambah jitter hingga 10% yang diabaikan pada tabel.
  Saat direktori gagal, percobaan ulang setelah 15 hingga 20 menit.
- Telemetri sukses 1 kali per jam mencakup descriptor, challenge dan submit.
- Hitung request klien menuju hostname Cloudflare, termasuk proxy iMac.
  Penggunaan CPU Worker, operasi database, biaya, cache hit, retry, blok baru,
  pengiriman, fan-out internal, unduhan engine dan trafik browser perlu dihitung
  terpisah. Tidak ada pengujian beban terhadap layanan publik.

Untuk 1 juta miner stabil dan satu polling penuh per menit, model menghasilkan
106,632 miliar request Cloudflare per hari pada mode standar dan 49,056 miliar
pada mode hemat. Dua polling penuh menghasilkan 53,376 miliar pada mode hemat.
Jika satu juta sesi baru dimulai merata dalam 60 detik, setiap direktori tetap
menerima sekitar 16.667 request/detik selama startup. Cache direktori tetap tersedia setelah
restart selama belum kedaluwarsa. --restarts menghitung restart tanpa cache valid. Unduhan GitHub untuk engine hanya diperlukan ketika paket lokal yang
valid tidak tersedia.

## Batas skala

Jutaan klien langsung tetap terlalu berat untuk satu relay komunitas. Contoh
target arsitektur, belum diterapkan: 1 juta miner dibagi ke 10.000 relay
independen, rata-rata 100 miner per relay. Bila hanya relay melakukan polling
hulu dengan pola hemat yang sama, bagian polling sync dan mempool menjadi
5.500 request/detik (10.000 x 33 / 60). Telemetri langsung, distribusi blok,
replikasi, cadangan dan discovery belum termasuk. Beban lokal pindah ke
relay. Pertahankan pilihan beberapa sumber independen dan validasi lokal.
Pengujian kapasitas, distribusi peer dan kegagalan relay diperlukan sebelum
menerapkan skema ini.

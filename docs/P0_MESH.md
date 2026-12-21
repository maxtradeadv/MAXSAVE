# Uji P0 mesh desktop

## Miner baru dan snapshot publik (#36)

Jalankan mesh sesuai [petunjuk desktop](NETWORK_ROADMAP.md). Jika berkas
rilis lokal hilang, ambil salinan dari peer HTTPS yang menjalankan listener
versi ini. Ganti HOST dengan nama peer yang sudah diketahui.

```sh
python3 scripts/mesh_release.py --peer https://HOST/api/v2/
```

Miner memeriksa SHA-256 yang dikunci dalam rilis sebelum membaca JSON.
Ukuran maksimum 4 MiB. Cache cadangan ada di
`~/.maxsave-online/public-release-v1.json`. Listener hanya membagikan byte
rilis yang cocok. Miner memakai snapshot saat jurnal kosong, checkpoint
aktif dan peer melaporkan cabang dengan tip rilis sebagai leluhur.
Cursor tetap milik jurnal lokal. Verifikasi frame baru dan audit historis
tetap berjalan. Snapshot arsip setiap 60 blok tidak otomatis menjadi pin
rilis. Peer baru tetap perlu alamat awal yang dapat dihubungi.

### Menghindari unduhan ulang saat startup (#36, #61)

Listener mesh dapat menyertakan `mesh_prefix_v1` pada status. Nilainya
adalah pin rilis publik bila seluruh baris awal jurnal cocok dengan urutan,
ID blok dan byte frame rilis. Listener menyimpan hasil selama versi SQLite
tetap sama. Sesudah perubahan, pemeriksaan ulang dibatasi satu kali per
30 detik. Selama jeda, petunjuk lama tidak dikirim.

Pada instalasi baru dengan checkpoint aktif, miner tetap memeriksa
kecocokan cabang dan memasang rilis lokal yang lolos pemeriksaan pin.
Jika petunjuk cocok, miner membandingkan kembali seluruh awalan lokal,
kemudian meminta baris batas dari peer melalui API blok biasa. Nomor
batas berasal dari panjang rilis lokal. Nomor urut, ID, parent dan data
baris batas harus cocok sebelum progres transport itu disimpan. Semua
frame sesudah batas tetap melewati jalur validasi biasa.

Petunjuk ini hanya membantu transfer. Peer dapat melaporkan pin publik
tanpa menyimpan riwayat lengkap. Jangan memakainya sebagai bukti kepemilikan
arsip atau independensi operator. Audit historis tetap berjalan. Jika
petunjuk tidak tersedia, pin berbeda atau batas tidak cocok, miner membaca
halaman biasa. Perilaku launcher lama dan klien mobile tetap sama.

## Replika dan deteksi rollback (#41, #43)

Siapkan dua direktori yang sudah ada di luar arsip. Simpan guard privat
pada volume independen. Gunakan tujuan replika khusus yang hanya bisa
ditulis proses tepercaya. Periksa mount sebelum mulai. Contoh untuk macOS
dengan arsip bawaan di ~/.maxsave-archive dan engine lokal terverifikasi.

```sh
python3 scripts/archive_guard.py init --guard /Volumes/Private/guard --native ./maxsave-rx-light
python3 scripts/archive_guard.py watch-replica --guard /Volumes/Private/guard --public /Volumes/Replica/public --segments 1 --native ./maxsave-rx-light
```

Jalankan init sekali setelah memeriksa arsip. Gunakan replicate untuk satu
putaran. Watch memeriksa setiap 300 detik. Segmen tersedia setelah 10.000
blok lengkap, maksimal 16 segmen per putaran. Hanya sajikan direktori
publik. Saat terjadi konflik atau kemunduran, hentikan publikasi dan
periksa volume serta riwayat cabang sebelum memulihkan. Jangan membuat
ulang guard untuk mengabaikan peringatan. Pemulihan semua volume ke versi
lama secara bersamaan bisa lolos dari deteksi.

## Perbandingan saldo (#44)

Python dan JavaScript menghitung SHA-256 atas domain MAXSAVE/state-comparison/v1
dengan terminator nol, genesis 32 byte, tip 32 byte dan ledger kanonis.
Vektor blok 60 menguji kesesuaian kedua implementasi. Nilai ini hanya
diagnostik lokal. Lihat [syarat kajian konsensus](PEER_RESILIENCE.md).

## Observasi jalur (#63–65)

Saat penemuan peer aktif, pertahankan satu jalur yang telah divalidasi
jika tersedia dan acak kelompok jaringan sebelum memilih alamat tambahan.
Gunakan subnet IP koneksi atau pemetaan ASN lokal. Alamat tanpa kelompok
tidak menambah keragaman. Banyak identitas tidak memberi suara tambahan.

Terminal melaporkan perubahan jalur utama. isolated berarti belum ada tip
peer terverifikasi, limited berarti kurang dari dua kelompok pada tip,
diverse berarti minimal dua, stalled menunjukkan ketertinggalan atau
stagnasi, dan fork menunjukkan cabang berbeda. Pemulihan mempercepat
pembandingan ulang saat isolated, stalled atau fork, maksimal sekali per
30 detik untuk pemicu ini. Pemilihan rantai tetap mengikuti validasi dan
kerja kumulatif. Peer yang menguasai semua jalur bisa menyembunyikan
rantai lain. Keragaman subnet tidak membuktikan independensi pemilik.

## Reproduksi

```sh
python3 -B -m unittest discover -s tests -p test_mesh_resilience.py
python3 -B -m unittest discover -s tests -p test_archive_guard.py
node --test research/mobile-miner/chainstate-cache.test.mjs
python3 -B scripts/verify_archive_guard.py --native ./maxsave-rx-light
```

Uji terakhir memakai RandomX asli dan proses replika terpisah melalui
loopback. Uji lapangan pada dua mesin independen dan pemutusan jaringan
fisik masih diperlukan untuk menilai perilaku operasional.

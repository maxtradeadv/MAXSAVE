# Audit riwayat dan checkpoint bergulir

Eksperimen ini tidak mengubah desain halaman, binary RandomX, aturan konsensus,
alamat wallet, atau cara memilih chain pada miner utama. Semua opsi baru
nonaktif secara default. Jalankan dari direktori repositori dengan Python
yang sama seperti miner. Untuk audit sensor dan arsip gunakan
`python -m pip install -r requirements-rolling.txt`.

## Pertumbuhan jurnal

Miner desktop dan daemon peer memakai indeks SQLite. Batas bawaan 10.000
entri pada indeks ini sudah dilepas. Identitas database lama dipertahankan
agar jurnal, cabang samping dan antrean publikasi tetap terbaca. Nomor
10.000 dalam identitas lama tetap menjadi bagian input HMAC. Batas yang
ditentukan secara eksplisit dan batas mode riset dalam memori tetap berlaku.
Pembaruan kode bisa memicu verifikasi ulang sekali karena fingerprint aturan
berubah. Sebelum kembali ke perangkat lunak lama, ingat bahwa versi lama
tidak bisa memuat jurnal yang sudah melewati batasnya.

Browser menyimpan indeks koin dengan struktur pohon yang berbagi bagian
yang tidak berubah antarblok. Cache frame IndexedDB dibaca maksimal 128
entri sekali baca. Cache proof terpisah tetap berotasi pada 10.000 bukti.
Checkpoint HMAC lokal browser maksimal 32 MiB, sedangkan berkas rilis
tetap dibatasi 4 MiB dan hash rilis tetap diperiksa. Jika checkpoint baru
terlalu besar, checkpoint terakhir tetap tersedia dan blok tambahan harus
diproses lagi saat restart. Batas ruang perangkat, kuota origin dan RAM
tetap berlaku. Jurnal dan indeks header masih tumbuh mengikuti riwayat.
Tidak ada pemangkasan otomatis data pengguna.

## Miner desktop

Tambahkan `--background-verify` ke perintah mining yang biasa dipakai.
Contoh untuk satu thread dengan mode hemat RAM

```sh
python -m maxsave.online --mine "$WALLET" --light --threads 1 --background-verify
```

Miner tetap memeriksa batas jurnal terhadap checkpoint lokal atau hash rilis
yang sudah dipin. Audit membaca jurnal lewat koneksi SQLite read-only. Audit
pertama memverifikasi jalur aktif dari genesis secara terpisah. Setelah itu
progres lokal dilindungi HMAC dan terikat versi kode serta engine. Jika
cabang berubah, audit mencoba kandidat 60 blok terakhir yang masih cocok.
Bila kandidat itu juga terlewati, audit kembali ke genesis.
Perubahan fingerprint kode juga dapat memicu audit ulang.

Di direktori data miner, `historical-audit/audit.sqlite3` menyimpan dua slot
untuk progres dan kandidat kelipatan 60 blok terbaru. Nomor urut relay dapat
mencakup cabang samping sehingga berbeda dari tinggi blok. Jadwal ini
tidak mengubah interval cache jurnal utama. Verifikasi akhir membandingkan
komitmen ledger, konteks header, target, tip, dan kerja kumulatif.

Sesi tambahan memakai RandomX light dengan estimasi 336 MiB. Jeda sembilan
kali lama verifikasi menargetkan sekitar 10% satu inti setelah inisialisasi.
Angka ini bukan batas CPU sistem. Audit memeriksa ruang disk dan, jika
tersedia melalui psutil, RAM, suhu dan baterai. Buat file
`historical-audit/pause` untuk menjeda audit. Hapus file pause untuk
mengizinkan percobaan ulang. Jika muncul `historical-audit/mismatch`,
miner berhenti. Simpan salinan jurnal, periksa bukti dan bandingkan tip
dengan node independen sebelum memulihkan data. Jangan menghapus penanda
hanya untuk melanjutkan mining.

## Browser

Untuk ikut mengaudit checkpoint rilis, gunakan profil uji dan jalankan
`localStorage.setItem("maxsave-background-verify","1")` di konsol origin
miner sebelum memulai sesi satu worker. Untuk menonaktifkan gunakan
`localStorage.removeItem("maxsave-background-verify")`. Audit memakai worker
kedua jika perangkat melaporkan RAM ≥4 GB dan ≥4 CPU logis, berhenti saat
tab disembunyikan, dan menunda ketika sisa baterai yang terdeteksi kurang
dari 30% tanpa pengisian. Lihat konsol untuk progres. Saat diaktifkan
audit membaca ulang aset rilis sekali per sesi dan menyimpan satu ledger
serta maksimal 2.113 header konteks di IndexedDB. Kunci HMAC hanya berlaku
di origin dan profil itu. Terminal dan browser tidak berbagi kunci privat.
Perubahan proof atau ledger yang terdeteksi menghentikan sesi dan menandai
rilis tersebut di localStorage. Jika API penyimpanan diblokir, penanda
mungkin tidak bertahan setelah tab ditutup.

## Operator peer

Gunakan direktori terpisah dari miner aktif. Setel ROOT ke direktori
operator, RX ke executable yang telah diverifikasi, PEER ke URL publik
HTTPS berakhiran /api/v2/. Tanpa --peer, alat mencoba discovery komunitas.
Alamat hasil discovery hanya menjadi sumber data.

```sh
python engine-v2/rolling_operator.py follow --root "$ROOT" --native "$RX" --peer "$PEER" --pages 16
```

Ulangi untuk mengikuti halaman berikutnya. Satu halaman maksimal delapan
blok. Follower mengulang bukti setiap blok dan berhenti jika cabang tidak
menyambung. Gunakan direktori baru untuk menilai fork lain. Jangan timpa
jurnal lama. Tiap 10.000 blok lengkap menghasilkan arsip Zstandard berisi
frame berurutan, checksum SHA-256 dan indeks di public-rolling/archive.
Setelah pembacaan ulang sukses, hanya tabel staging follower yang dipangkas.
Ia menyimpan 720 blok terakhir dari segmen itu ditambah ekor yang belum
diarsipkan. Arsip permanen bertambah seiring waktu. Jurnal utama tetap utuh.

Untuk melanjutkan unduhan segmen, ambil hash blok sebelum segmen dan hash
akhir dari katalog yang diverifikasi secara independen. Ulangi perintah
setelah koneksi terputus. Cache unduhan berada di ROOT/downloads.

```sh
python engine-v2/rolling_operator.py recover --root "$ROOT" --native "$RX" --peer "$PEER" --end 10000 --parent "$PARENT" --tip "$TIP"
```

## Persetujuan publik

Tidak ada kunci operator bawaan. Sediakan berkas JSON lokal dengan epoch
positif, minimum_height positif dan keys berupa tiga kunci publik Ed25519
berbeda, masing-masing 64 karakter hex kecil. Verifikasi kebijakan di luar
jalur peer. Rotasi memerlukan kebijakan baru yang didistribusikan secara
tepercaya, epoch lebih tinggi dan batas tinggi yang tidak mundur.
Dua dari tiga operator independen harus menyetujui metadata yang sama.
Gunakan kunci khusus checkpoint dalam PEM terenkripsi. Jangan gunakan
kunci wallet atau kunci rilis executable. Tentukan waktu kedaluwarsa Unix
yang sama, paling lama 30 hari ke depan.

```sh
python engine-v2/rolling_operator.py endorse --root "$ROOT" --native "$RX" --follower --policy "$POLICY" --pem "$PEM" --expires "$EXPIRY" --vote-out vote-a.json
python engine-v2/rolling_operator.py publish --root "$ROOT" --native "$RX" --follower --policy "$POLICY" --vote vote-a.json --vote vote-b.json
```

Tanpa --follower, kedua perintah membaca kandidat audit desktop saat miner
berhenti. Publikasi memeriksa suara terhadap kandidat lokal lalu mengganti
public-rolling/latest.bin secara atomik. Hanya file publik yang boleh
berada di direktori itu. Tambahkan `--rolling-dir "$ROOT/public-rolling"`
ke peer_daemon.py untuk menyajikan endpoint rolling dan archive. Tidak
ada polling Cloudflare tambahan secara default.

```sh
python engine-v2/rolling_operator.py fetch --root "$ROOT" --native "$RX" --policy "$POLICY" --peer "$PEER"
```

Fetch memeriksa kuorum, masa berlaku, batas rollback, digest, ledger dan
suffix lokal. Snapshot kuorum disimpan terpisah di assumed/latest.bin.
Setelah tiap halaman lengkap, progres disimpan atomik di assumed/suffix.bin.
HMAC progres terikat pada kunci lokal, versi aturan dan isi checkpoint.
Jika peer hanya menyediakan blok, alat memeriksa kembali tanda tangan
dan masa berlaku checkpoint lokal. Jika checkpoint berubah atau cache
rusak, sinkronisasi dimulai dari checkpoint sah yang dipilih. Peer yang
mengembalikan halaman kosong tidak menghentikan pemeriksaan peer lain.

Jika halaman rusak, seluruh perubahan dari halaman itu dibuang dan alat
mencoba peer lain. Saat tip lokal tak dikenal, peer dapat mengirim cabang
alternatif mulai dari checkpoint bertanda tangan yang sama. Alat mencoba
perpanjangan langsung lebih dahulu. Cabang alternatif hanya mengganti
progres tersimpan setelah kerja kumulatif terverifikasinya lebih besar.
Jika batas halaman tercapai lebih dulu, ulangi dengan --pages lebih besar.
Dua checkpoint sah dengan tinggi sama dan digest berbeda menghentikan
fetch. Selidiki perbedaan dengan operator sebelum melanjutkan.

Kuorum tidak membuktikan kelengkapan riwayat atau bahwa peer sudah berada
di tip global. Pruning jurnal utama dan pemulihan fork lintas arsip
otomatis belum tersedia.

## Koordinasi otomatis per 60 blok

Mode ini untuk operator independen yang sudah menyepakati tiga kunci
publik, epoch dan minimum_height melalui saluran tepercaya. Tidak ada
kebijakan atau kunci produksi yang dipasang otomatis. Gunakan direktori
operator dan proses terpisah dari daemon peer serta miner.

```sh
python engine-v2/rolling_operator.py watch --root "$ROOT" --native "$RX" --policy "$POLICY" --pem "$PEM" --peer "$PEER"
```

Dengan --pem, operator memberi izin untuk menandatangani kandidat terbaru
secara otomatis selama proses berjalan. Kata sandi diminta sekali dan
kunci tetap di memori proses. Jangan memakai kunci ini untuk penandatanganan
manual paralel. Tanpa --pem, proses hanya mengumpulkan suara. Ulangi
--peer untuk beberapa peer HTTPS publik atau hilangkan untuk discovery.
Sediakan peer lain yang juga melayani rolling-vote melalui peer_daemon.py
dengan --rolling-dir. Direktori publik hanya berisi vote.json, latest.bin
dan arsip. Jangan arahkan ke direktori kunci atau data pribadi.

Setiap putaran mengikuti cabang dengan verifikasi lokal penuh, memeriksa
tip terhadap status peer, lalu memilih kelipatan 60 terakhir. Selama
mengejar ketertinggalan, batas antara tidak diterbitkan. Waktu tunggu
antarputaran 60 detik. Keputusan tanda tangan disimpan sebelum suara
dibagikan. Proses menolak kemunduran tinggi dan perubahan digest pada
tinggi sama dalam epoch tersebut. Jangan hapus database keputusan ini.
Masa berlaku bersama berakhir pada tengah malam UTC delapan tanggal
kalender setelah tanggal penandatanganan. Dua kunci berbeda harus
menyetujui metadata yang persis sama. Konflik perlu investigasi operator.

## Miner desktop dengan kuorum

Miner biasa dan browser tetap memakai checkpoint rilis yang telah dipin
dan cache lokal. Browser belum mengonsumsi snapshot kuorum. Hanya setelah
kebijakan dan peer siap, jalankan miner desktop dengan opsi berikut.

```sh
python -m maxsave.online --mine "$WALLET" --light --threads 1 --checkpoint-policy "$POLICY" --miner-data-dir "$MINER"
```

Gunakan direktori baru untuk bootstrap cepat. Jurnal lama yang ada tetap
dibuka dan diperiksa untuk melindungi progres dan antrean. Mode ini hanya
menggunakan peer HTTPS publik. Tanpa seed eksplisit, sumber diambil dari
discovery. Kuorum dipilih saat startup. Jika kredensial tidak valid,
kuorum hilang tanpa snapshot lokal sah, atau masa berlaku berakhir, mode
ini berhenti. Jalankan ulang untuk mengambil pembaruan. Untuk kembali ke
mode rilis, hilangkan --checkpoint-policy setelah menyelesaikan pengiriman.

Miner memverifikasi blok lanjutan secara lokal dan menunggu tip yang
cocok di peer. Kerja kumulatif harus mencapai batas riwayat rilis,
jurnal lokal dan tip sesi sebelumnya. State assumed terpisah dari
v2.sqlite3 dan tidak menjadi kandidat tanda tangan. Blok lokal yang belum
diakui disimpan di assumed/delivery.bin dan dicoba ulang sebelum mining
berlanjut. Pertahankan kebijakan dan kunci lokal saat masih ada pengiriman.
Mode ini memerlukan antrean pembayaran lokal kosong. Transaksi peer tetap
melalui validasi lokal. Jalankan layanan arsip dan audit penuh secara
terpisah. Mode ini tidak dapat digabungkan dengan --serve-peer,
--background-verify, --resume-offline, --cloud-gateway atau --no-secure-resume.

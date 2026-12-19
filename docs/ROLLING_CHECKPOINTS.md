# Audit riwayat dan checkpoint bergulir

Eksperimen ini tidak mengubah desain halaman, binary RandomX, aturan konsensus,
alamat wallet, atau cara memilih chain pada miner utama. Miner mengambil blok tambahan dari relay dan membuat checkpoint di perangkat.
Tidak ada daftar penanda tangan checkpoint atau layanan yang memilih rantai.
Relay Coin menyimpan frame mentah, termasuk cabang samping. Angka 60
mengacu pada tinggi rantai aktif di miner. Relay tidak menerbitkan saldo
tepercaya setiap 60 blok. Jika perangkat belum punya riwayat, titik awal
cepat adalah berkas rilis yang hash-nya terkunci dan batasnya cocok dengan
relay. Blok sesudahnya tetap diperiksa sebelum mining. Audit riwayat yang
tercakup berkas rilis berjalan bersamaan dengan mining jika sumber daya cukup.
Selama audit belum selesai, riwayat tersebut masih mengandalkan pin rilis. Jalankan dari direktori repositori dengan Python
yang sama seperti miner. Untuk audit sensor dan arsip gunakan
`python -m pip install -r requirements-rolling.txt`.

## Penanda jaringan setiap 60 blok

Peer native mengembalikan `checkpoint` dalam respons `/api/v2/status`
dan `/api/v2/branch` mulai tinggi 60. Isinya `height` dan `id` (hash blok)
pada kelipatan 60 terakhir di jalur aktif. Contohnya, untuk tip 4.017
peer mengembalikan blok 3.960. Setelah reorganisasi, hash mengikuti
cabang aktif saat permintaan diproses. Peer cukup membaca header maksimal
59 langkah ke belakang. Tidak ada tabel baru, penulisan berkala ke
Cloudflare, atau permintaan terpisah untuk penanda ini.

Pencarian leluhur bersama di desktop dan browser memasukkan batas lokal
terakhir di antara maksimal 12 ID, termasuk genesis. Jika cabang berbeda
sesudah batas itu, peer dapat mengirim blok sesudah batas yang cocok.
Saat tip yang diumumkan sudah tersedia secara lokal, klien memeriksa
penanda pada cabang tersebut. ID yang salah tidak boleh dipakai untuk
memajukan cursor. Peer lama yang tidak mengirim penanda tetap didukung.

Penanda tidak membuktikan saldo, kelengkapan arsip, atau kerja kumulatif.
Klien tidak memasukkan state jarak jauh dan tetap memeriksa blok tambahan.
Perangkat baru masih memerlukan checkpoint rilis atau verifikasi dari
genesis. Untuk menerima penanda melalui bridge iMac, proses peer di balik
bridge juga perlu menjalankan versi yang mendukungnya.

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

Audit berjalan otomatis saat checkpoint lokal aman tersedia. Opsi
`--background-verify` meminta audit secara eksplisit dan menghentikan
startup bila penyimpanan aman tidak tersedia.
Contoh untuk satu thread dengan mode hemat RAM

```sh
python -m maxsave.online --mine "$WALLET" --light --threads 1
```

Miner tetap memeriksa batas jurnal terhadap checkpoint lokal atau hash rilis
yang sudah dipin. Audit membaca jurnal lewat koneksi SQLite read-only. Audit
pertama memverifikasi jalur aktif dari genesis secara terpisah. Setelah itu
progres lokal dilindungi HMAC dan terikat versi kode serta engine. Jika
cabang berubah, audit mencoba kandidat 60 blok terakhir yang masih cocok.
Jika tidak ada batas lokal yang cocok, audit kembali ke genesis.
Perubahan fingerprint kode juga dapat memicu audit ulang.

Di direktori data miner, `historical-audit/audit.sqlite3` menyimpan tiga slot
untuk progres, kandidat kelipatan 60 blok terbaru, dan status lokal pada
batas arsip 10.000 blok terakhir. Jika progres rusak atau cabang berubah,
audit mencoba slot yang masih terautentikasi dan terhubung ke tip tujuan.
Slot arsip menyimpan kondisi hasil verifikasi lokal, tanpa menyalin semua
frame arsip. Jurnal mentah tetap diperlukan untuk memeriksa blok sesudahnya. Nomor urut relay dapat
mencakup cabang samping sehingga berbeda dari tinggi blok. Jurnal utama menyimpan checkpoint saat melewati kelipatan 60 blok,
setelah 60 entri jurnal, atau saat berhenti dengan normal jika ada perubahan. Verifikasi akhir membandingkan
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

Audit otomatis memakai antrean worker mining utama, termasuk pada perangkat
satu worker. Penambangan dapat melambat. Blok sesudah batas rilis diperiksa
langsung saat sinkronisasi. Browser menyimpan checkpoint setelah halaman
yang melewati kelipatan 60 blok atau setelah 60 entri, dan saat sinkronisasi
selesai, jika tidak ada blok lokal tertunda. Progres audit terpisah disimpan
setiap 60 blok atau setelah 30 detik saat blok berikutnya selesai diverifikasi,
agar sesi pendek tetap membuat kemajuan tanpa mengirim data ke relay. Audit berhenti saat
tab disembunyikan, dan menunda ketika sisa baterai yang terdeteksi kurang
dari 30% tanpa pengisian. Lihat konsol untuk progres. Bila penyimpanan aman tersedia,
audit memakai kembali berkas rilis sesi tersebut atau mengambilnya bila perlu. Setelah audit selesai, pemeriksaan berikutnya memakai hasil lokal terautentikasi dan menyimpan satu ledger
serta maksimal 2.113 header konteks di IndexedDB. Kunci HMAC hanya berlaku
di origin dan profil itu. Terminal dan browser tidak berbagi kunci privat.
Perubahan proof atau ledger yang terdeteksi menghentikan sesi dan menandai
rilis tersebut di localStorage. Jika API penyimpanan diblokir, penanda
mungkin tidak bertahan setelah tab ditutup.

### Pemulihan audit otomatis di browser

Mulai versi ini, setiap kali audit menyimpan progres, IndexedDB menyimpan
satu bukti kecil dalam transaksi yang sama. Bukti mencatat ID blok, status
penyelesaian, dan salinan tag HMAC audit. Jika rekaman audit utama rusak
atau hilang, browser mencari blok itu di cabang aktif lokal dan menyusun
ulang ledger serta konteks header dari riwayat yang sudah tersedia.
Browser memeriksa hasilnya memakai tag asli sebelum memulihkan progres.
Ia tidak menandatangani ulang saldo dari relay untuk membenarkannya.

Pemulihan ini tidak memerlukan permintaan tambahan ke Cloudflare atau
peer. Audit yang belum selesai tetap memerlukan blok rilis untuk sisa
riwayat. Jika kunci, versi pemeriksa, cabang, atau isi ledger tidak cocok,
bukti tidak dipakai dan audit dapat dimulai ulang. Menghapus seluruh data
situs juga menghapus kunci dan bukti. Rekaman lama yang masih valid tetap
dapat digunakan dan mendapat bukti pada penyimpanan audit selanjutnya.

## Arsip peer

Gunakan direktori terpisah dari miner aktif. Setel ROOT ke direktori
arsip, RX ke executable yang telah diverifikasi, PEER ke URL publik
HTTPS berakhiran /api/v2/. Tanpa --peer, alat mencoba discovery komunitas.
Alamat hasil discovery hanya menjadi sumber data.

```sh
python engine-v2/archive_node.py follow --root "$ROOT" --native "$RX" --peer "$PEER" --pages 16
```

Ganti `follow` dengan `watch` untuk mengulang otomatis setiap 60 detik tanpa kunci operator. Interval polling ini terpisah dari checkpoint setiap 60 blok. Satu halaman maksimal delapan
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
python engine-v2/archive_node.py recover --root "$ROOT" --native "$RX" --peer "$PEER" --end 10000 --parent "$PARENT" --tip "$TIP"
```

## Pemulihan snapshot audit desktop

Setelah memverifikasi setiap kelipatan 60 blok, auditor menyimpan satu
bukti lokal terbaru di tabel `last_receipt` dalam `historical-audit/audit.sqlite3`.
Bukti itu mencakup tinggi, ID blok, ukuran dan SHA-256 dari serialisasi
kanonis ledger beserta konteks konsensus. HMAC mengikat bukti ke rahasia
perangkat dan versi aturan lokal. Perubahan kode atau engine dapat
membatalkan bukti lama. Kunci dan HMAC tetap di perangkat.

Node arsip yang menjalankan `follow`, `watch`, atau `recover` menyimpan satu
snapshot publik terbaru di `$ROOT/public-rolling/ledger-latest.bin` setelah
verifikasi lokal mencapai kelipatan 60. Penulisan memakai penggantian file
atomik. Peer native dengan `--rolling-dir "$ROOT/public-rolling"` dapat
melayani potongan maksimal 256 KiB melalui
`GET /api/v2/ledger-snapshot?digest=...&offset=...`. Gunakan direktori
publik khusus arsip. Endpoint ini tidak memerlukan perubahan di relay Coin.

Untuk memulihkan audit ketika slot progres dan kandidat sama-sama rusak
atau hilang, hentikan miner desktop dan gunakan direktori miner yang sama.
`PEER` adalah URL HTTPS peer arsip berakhiran `/api/v2/` yang mendukung
endpoint tersebut. Tambahkan opsi `--peer` lagi untuk sumber alternatif.

```sh
python engine-v2/archive_node.py restore-audit --root "$MINER_DIR" --native "$RX" --peer "$PEER"
```

Perintah memeriksa bukti lokal sebelum mengunduh, lalu mencocokkan ukuran
dan hash lengkap sebelum membaca ledger. Hanya slot kandidat audit yang
dipulihkan. Saat miner berjalan lagi, auditor memeriksa hubungan kandidat
dengan cabang tujuan sebelum memproses blok berikutnya. Jurnal mining,
saldo wallet, cursor relay, dan penanda karantina tidak diubah.

Jika snapshot di peer sudah berganti, bukti lokal hilang atau rusak, atau
perangkat belum pernah mengaudit batas itu, lanjutkan audit biasa dari
data lokal yang valid. Perangkat baru tidak dapat mengesahkan saldo hanya
dari hash blok atau klaim peer. Pemulihan ini tidak mempercepat sinkronisasi
pertama perangkat baru. Browser memakai pemulihan lokal yang dijelaskan di atas.

## Mengejar jurnal relay dengan halaman lebih besar

Relay yang mendukungnya mengumumkan `block_page_limit: 60` lewat status.
Saat tertinggal lebih dari delapan entri, klien dapat meminta
`GET /api/v2/blocks?after=N&limit=60`. Permintaan lama tetap mendapat
maksimal delapan entri. Jika bridge lama menolak parameter dengan HTTP
400, klien mengulang dari posisi yang sama tanpa opsi tersebut.

Server membatasi ukuran halaman di bawah 800.000 byte. Respons pendek
tetap dapat memiliki kelanjutan. Klien mengikuti nomor urut aktual dan
meminta halaman berikutnya sampai mendapat halaman kosong. Setiap blok
tetap melalui pemeriksaan lokal. Angka 60 di sini adalah batas jumlah
entri per permintaan, terpisah dari jadwal checkpoint tinggi rantai aktif.

Simulasi gateway untuk 1.000 entri kecil membutuhkan 17 halaman data
dibanding 125 halaman lama, tanpa menghitung pemeriksaan status, batas
checkpoint, dan halaman kosong terakhir. Jumlah pembacaan baris database
dan biaya pemeriksaan RandomX tidak otomatis turun dengan rasio yang sama.

## Pemulihan pada batas arsip

Tinggi 10.000 berada di antara checkpoint 9.960 dan 10.020. Follower
menyimpan slot arsip tepat di 10.000 meskipun halaman berlanjut. Bila
progres rusak, miner mencoba cadangan sah yang paling tinggi lebih dulu
dan mencocokkan leluhur. Follower memakai slot lokal terautentikasi
terbaru, memeriksa jumlah baris segmen yang belum lengkap, lalu menghapus
hanya ekor staging sesudah titik tersebut untuk diunduh dan diverifikasi
lagi. Bila seluruh slot rusak, follower berhenti dan mempertahankan staging.
Selama pergantian peer, transaksi halaman yang gagal dibatalkan hingga
simpanan terakhir. Jurnal mining dan arsip permanen tetap utuh.

Untuk menyiapkan checkpoint rilis berikutnya lihat
[prosedur rilis](MINING_CHECKPOINT.md#preparing-the-next-aligned-candidate).
Penyiapan ini membutuhkan verifikasi penuh di mesin pembuat rilis.
Tidak ada kunci operator, pemungutan suara, atau penerimaan otomatis
saldo dari relay.

## Mencoba beberapa peer saat pemulihan

Untuk `recover`, tetap gunakan tinggi akhir, parent dan tip yang sudah
diverifikasi sendiri. Berikan beberapa `--peer` atau biarkan discovery
mencari peer. Bila satu peer gagal, unduhan mencoba peer berikutnya
dengan batas yang sama. Potongan lama bisa dilanjutkan jika digest cocok.
Bila digest akhir gagal setelah resume, klien membuang berkas parsial
dan mencoba sekali dari awal pada peer yang sama. Semua frame tetap
diperiksa sebelum dipakai follower.

Untuk memulihkan audit lokal tanpa daftar peer manual, hentikan miner dan
gunakan direktori miner yang sama.

```sh
python engine-v2/archive_node.py restore-audit --root "$MINER_DIR" --native "$RX" --discover
```

Discovery baru dimulai setelah pemeriksaan bukti audit lokal dan kegagalan
pemulihan dari slot progres dan kandidat. Peer arsip harus menyediakan
digest snapshot yang cocok. Perintah tidak mengirim kunci lokal atau
alamat wallet. Perangkat baru yang belum punya bukti tetap memakai
checkpoint rilis. Perubahan kode atau binary dapat membatalkan bukti lama.

## Follower di iMac yang menjalankan relay

Jika relay lokal sudah melayani `http://127.0.0.1:18444/api/v2/status`,
gunakan opsi khusus berikut dari direktori MAXSAVE. Gunakan direktori
arsip terpisah dan executable native yang sudah diverifikasi.

```sh
.venv/bin/python engine-v2/archive_node.py watch --local-relay --root "$HOME/.maxsave-archive" --native ./maxsave-rx-light
```

Opsi ini hanya berlaku untuk `follow` dan `watch`. Klien membaca endpoint
cabang loopback tanpa discovery, Cloudflare atau pembukaan port baru.
Semua blok tetap diverifikasi dengan RandomX. Audit arsip pertama dimulai
dari genesis dan memakai CPU. Ini terpisah dari sinkronisasi miner.
Gunakan `follow --local-relay --pages 1` dengan root dan native yang sama
untuk percobaan satu halaman sebelum menjalankan watch.

Dalam mode discovery, `watch` mencoba ulang setelah 60 detik bila belum
menemukan peer dan mempertahankan daftar terakhir jika refresh gagal.
`--peer` tetap menggunakan transport untuk peer publik HTTPS.

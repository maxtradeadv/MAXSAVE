# Uji dua perangkat dan pemulihan multisumber

## Startup tanpa layanan resmi (#9 dan #60)

Siapkan salinan aplikasi tepercaya, Python beserta dependensi, ZIP engine
resmi sesuai platform di folder Downloads, dan sedikitnya satu alamat peer
komunitas yang dapat dijangkau. Peer harus menjalankan listener mesh yang
menyediakan rilis dengan pin yang sama. Pilih operator terpisah dari relay
iMac resmi. Daftar seed tetap harus didapat sebelumnya, misalnya melalui
pertukaran langsung dengan operator komunitas.

Bila JSON checkpoint tidak tersedia, gunakan opsi berikut. Ganti ALAMAT
dengan alamat mining publik dan HOST dengan nama peer HTTPS. Ulangi
`--peer` untuk menyediakan sumber alternatif. Jika sudah menyiapkan
`~/.maxsave-discovery/peer-seeds-v2.json`, hilangkan seluruh argumen
`--peer` untuk memakai daftar lokal tersebut.

```sh
.venv/bin/python scripts/mesh_miner.py --mine ALAMAT --light --mesh-metrics --recover-release --peer https://HOST/api/v2/
```

Opsi ini memeriksa checkpoint lokal dan cache dahulu. Jika keduanya tidak
valid, launcher mencoba sumber yang dikonfigurasi secara berurutan sebelum
mining. Setiap sumber baru dimulai dari offset nol. Potongan maksimal 256
KiB, batas file 4 MiB dan jeda permintaan mengikuti anggaran `--peer-kib`
sampai 512 KiB/detik. Hanya hasil lengkap dengan hash rilis yang sesuai
yang menggantikan cache secara atomik. Jika semua sumber gagal, opsi ini
menghentikan startup. Tanpa opsi ini, perilaku sebelumnya tetap berlaku.
Pemeriksaan cabang dan audit historis tetap diperlukan.

### Uji terisolasi dengan engine lokal

Perintah berikut memakai direktori sementara dan alamat acak pada sistem
POSIX x86-64 yang didukung. Ganti ZIP dengan path arsip bertanda tangan.

```sh
.venv/bin/python scripts/verify_mesh_startup.py --archive ZIP --peer-only --light
.venv/bin/python scripts/verify_mesh_startup.py --archive ZIP --peer-only
```

Hanya peer uji yang disiapkan dengan checkpoint. Launcher memakai jurnal
kosong dan daftar seed lokal. Proses penguji membatasi koneksi dan resolusi
alamat Python pada launcher ke alamat serta port peer loopback. Pengujian
gagal bila mendeteksi percobaan lain, cache tidak cocok, atau batch pertama
terjadi tanpa penanda awal audit pada tinggi rilis. Pembatasan ini tidak
mengisolasi jaringan pada tingkat OS atau proses native.

Hasil satu percobaan per mode di Linux, tinggi 3.240 dan 3.386 frame

| Mode | Selaras | Batch pertama | Payload peer |
|---|---:|---:|---:|
| Ringan | 7,672 dtk | 12,324 dtk | 3.697.548 byte |
| Standar | 7,518 dtk | 55,485 dtk | 3.697.548 byte |

Ukuran mencakup transfer checkpoint. Pengujian berhenti setelah batch
pertama. Durasi audit penuh, waktu unduh paket awal dan ketahanan pada
internet nyata belum diukur. Uji fisik berikut tetap diperlukan.

## Uji dua Mac tanpa layanan pusat

Gunakan dua instalasi pada commit yang sama dengan Python dan engine lokal
yang sudah diverifikasi. Uji memakai dua blok historis dari rilis dan database
sementara. Tidak perlu alamat wallet dan tidak perlu menghentikan arsip iMac.
Untuk membuktikan kemandirian dari layanan pusat, putuskan akses internet
selama uji sambil mempertahankan LAN. Gunakan koneksi SSH yang sudah diizinkan
dan verifikasi identitas host. Jangan membuka port miner ke internet.

Di iMac, jalankan dari direktori MAXSAVE. Penerima menunggu hingga 300 detik.

```sh
.venv/bin/python scripts/verify_peer_pipeline.py --native ./maxsave-rx-light --listen 49237
```

Di MacBook, ganti IP_IMAC dengan IPv4 LAN iMac dan mac dengan nama akun
yang sesuai. Biarkan tunnel di terminal pertama tetap terbuka.

```sh
ssh -N -o ExitOnForwardFailure=yes -L 127.0.0.1:49238:127.0.0.1:49237 mac@IP_IMAC
```

Di terminal kedua MacBook, dari direktori MAXSAVE, jalankan perintah berikut.

```sh
.venv/bin/python scripts/verify_peer_pipeline.py --native ./maxsave-rx-light --connect 49238
```

Penerima mengirim blok pertama. Pengirim memverifikasinya dan mengirim blok
kedua. Simpan kedua hasil dan commit dari `git rev-parse HEAD`. Cari
`Receiver verified 2` dan `Sender ACK 2` dengan hash identik. Untuk data rilis
saat ini hash tersebut adalah
`60778be67d9d008f48160cf9a8f38b8efcc1042f5b873bdffcec99c12281cc91`.
Tutup tunnel dengan Ctrl+C. Uji ini mengukur pertukaran dan verifikasi lokal.
Ketersediaan internet, penemuan peer otomatis, serangan isolasi dan operasi
mining berhari-hari perlu diuji terpisah. Tanpa opsi peran, skrip tetap
menjalankan dua proses di satu mesin.

## Pemulihan audit dengan beberapa sumber

`scripts/mesh_restore.py` adalah alat pemulihan manual. Jalankan hanya ketika
penulis database terkait sudah berhenti dan ada cadangan privat. Jangan jalankan
pada data sehat. Pilih 2–8 URL API HTTPS publik yang memang melayani data
arsip yang sama. Tidak ada pencarian alamat otomatis. Contoh memakai variabel
shell yang perlu diisi dari konfigurasi pemilik perangkat.

```sh
.venv/bin/python scripts/mesh_restore.py restore-audit \
  --root "$HOME/.maxsave-online" --native ./maxsave-rx-light \
  --peer "$PEER_A" --peer "$PEER_B"
```

Pemulihan snapshot memerlukan bukti audit lokal yang masih valid, kunci
lokal dan slot audit rusak atau hilang. Karantina mismatch tetap berlaku.
Snapshot yang diunduh harus sama persis dengan digest lokal dan sesuai
dengan tinggi serta tip audit. Hasil masuk slot kandidat. Audit berikutnya
tetap memeriksa kaitan dengan riwayat. Miner baru tanpa bukti lokal tidak
dapat memakai jalur ini untuk mengambil status sembarang peer.

Untuk segmen 10.000 blok diperlukan paket zstandard. Ambil batas segmen,
parent dan tip dari katalog terverifikasi secara independen. Gunakan root arsip
yang sudah mencapai awal segmen. Jangan memakai batas dari pihak pengirim saja.

```sh
.venv/bin/python scripts/mesh_restore.py recover \
  --root "$HOME/.maxsave-archive" --native ./maxsave-rx-light \
  --end "$END" --parent "$PARENT" --tip "$TIP" \
  --peer "$PEER_A" --peer "$PEER_B"
```

Setiap potongan hingga 256 KiB diambil bergiliran secara serial. Jika peer
putus, alamat tersebut dilewati selama percobaan campuran. Rentang yang gagal
dicoba ulang pada sumber lain dengan digest dan offset yang sama. Jika isi
gabungan gagal verifikasi, jalur lama mencoba tiap sumber sendiri. Ini bisa
menambah trafik saat data salah. Pemeriksaan arsip dan replay blok tetap
dilakukan secara lokal. Alat ini tidak mengubah layanan arsip yang sedang
berjalan dan tidak mempublikasikan kunci atau bukti privat.

Uji tanpa jaringan publik dapat dijalankan dari direktori proyek.

```sh
python3 -B -m unittest discover -s tests -p test_mesh_restore.py
```

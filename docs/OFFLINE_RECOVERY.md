# Uji dua perangkat dan pemulihan multisumber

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

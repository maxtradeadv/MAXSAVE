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
valid, launcher mengambil potongan terkompresi bergiliran dari maksimal
delapan URL yang dikonfigurasi. Permintaan tetap serial. Saat satu sumber
putus, sumber berikutnya diminta melanjutkan offset yang belum diterima.
Potongan maksimal 256 KiB, batas file 4 MiB dan jeda permintaan mengikuti
anggaran `--peer-kib`
sampai 512 KiB/detik. Hanya hasil lengkap dengan hash rilis yang sesuai
yang menggantikan cache secara atomik. Jika semua sumber gagal, opsi ini
menghentikan startup. Tanpa opsi ini, perilaku sebelumnya tetap berlaku.
Pemeriksaan cabang dan audit historis tetap diperlukan.

Setiap potongan diperiksa terhadap genesis, offset, panjang dan ukuran
total. Potongan sementara hanya ada di memori. Bila gabungan gagal
didekompresi atau gagal pemeriksaan pin, klien mencoba lagi per sumber
yang masih memenuhi syarat dari awal. Format lama hanya dicoba setelah
HTTP 404 untuk offset nol terkompresi pada sumber itu. Pemulihan ulang
bisa menambah trafik. Proses baru tidak meneruskan unduhan parsial.

Pada jurnal yang baru dipasang dari rilis, setiap relay tambahan harus
menunjukkan cabang yang cocok, pin dan batas jurnalnya sendiri. Klien
mencocokkan seluruh awalan lokal dengan rilis dan memeriksa frame batas
dari relay sebelum melewati awalan itu. Jika tidak cocok, sinkronisasi
normal tetap memeriksa blok. Tidak ada posisi baca yang disalin antarrelay.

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
pertama. Waktu unduh paket awal dan ketahanan pada internet nyata
belum diukur. Uji fisik berikut tetap diperlukan.

### Audit penuh sambil mining

Uji terpisah dengan [perintah audit penuh](MESH_FIELD.md) pada Linux x64
mode ringan memakai ZIP resmi lokal, direktori baru, dua relay loopback
dan enam seed yang menolak koneksi. Setelah transfer terputus, pengambilan
dilanjutkan dari offset 262.144. Total payload peer 4.749.119 byte.
Batch pertama tercapai 4,810 detik sejak launcher dijalankan. State hasil
audit cocok dengan cabang aktif di blok 3.240 setelah 7.052,323 detik.

Dalam 115 jendela lengkap (6.988,442 detik), miner melakukan 34.330
percobaan. Laju efektif 4,912 H/s dan laju saat mining aktif 5,001 H/s.
Porsi waktu mining 98,23% melewati target 90% untuk metrik ini.
Pengukuran ini belum membandingkan laju dengan sesi tanpa audit atau
membuktikan bootstrap lintas operator di internet.

Pada uji lanjutan Linux x64 satu thread dengan `--compare-after`, enam
seed mati, dua relay lokal dan transfer terputus, batch pertama tercapai
5,515 detik sejak launcher dimulai. State cocok di blok 3.240 setelah
7.216,509 detik. Selama audit ada 34.704 percobaan dalam 7.179,421 detik
(118 jendela, 4,834 H/s). Setelah membuang jendela peralihan, lima
jendela berikutnya menghasilkan 1.384 percobaan dalam 303,577 detik
(4,559 H/s). Rasio 106,03% melewati ambang 90% dalam sesi ini. Perubahan
beban host dan durasi pengamatan berbeda membatasi kesimpulan. Angka ini
tidak membuktikan percepatan atau hasil yang sama pada perangkat lain.

### Tujuh seed tidak tersedia (#61–62)

```sh
.venv/bin/python scripts/verify_mesh_startup.py --archive ZIP --peer-only --offline-seeds 7 --light
.venv/bin/python scripts/verify_mesh_startup.py --archive ZIP --peer-only --offline-seeds 7
```

Tujuh port TCP loopback dicadangkan tanpa listener sebelum satu peer aktif
dalam daftar seed. Penguji memeriksa bahwa launcher mencoba ketujuh port.
Koneksi yang ditolak tidak mengonsumsi jeda payload berikutnya. Jeda untuk
transfer sukses dan kegagalan lain tetap berlaku. Timeout, kehilangan paket,
DNS dan latensi internet tidak dimodelkan.

Hasil Linux x86-64 dengan ZIP lokal dan jurnal kosong, tinggi 3.240,
3.386 frame. Satuan detik, dari sebelum peluncuran proses hingga penguji
membaca penanda batch pertama (`launcher_to_batch_s`). Metrik ini terpisah
dari `first_batch_s` yang dihitung oleh miner.

| Mode | Tanpa seed mati | 7 ditolak sebelum perubahan | 7 ditolak sesudah perubahan |
|---|---:|---:|---:|
| Ringan | 11,754 | 17,441 | 12,053 |
| Standar | 55,784 | 65,932 | 59,547 / 55,645 / 57,101 |

Setiap nilai berasal dari satu peluncuran. Pada tiga percobaan standar
setelah perubahan, penanda selaras muncul pada 7,547–7,649 detik menurut
jam miner. Audit latar sudah dimulai ketika batch pertama selesai.
Median 57,101 detik pada tiga percobaan tidak menjamin target di perangkat
lain. Satu peer aktif hanya memberi satu sumber pengamatan.

### Kompresi checkpoint pada peer desktop

Kedua alat pemulihan meminta aliran zlib dari peer. Listener menyimpan
satu salinan terkompresi dalam memori. Versi lama tetap dapat meminta byte
asli. Klien baru mengulang dengan format lama hanya jika permintaan awal
mendapat HTTP 404. Panjang data masuk dan keluaran dibatasi 4 MiB terpisah.
Klien menolak aliran terpotong, data tambahan dan isi yang tidak cocok
dengan pin SHA-256 sebelum menyimpan cache. Cache di disk tetap berformat asli.

Pengukuran ulang dengan perintah tujuh seed mati di atas, jurnal kosong,
relay lokal, ZIP Linux x64 dan checkpoint yang sama. Batch pertama dihitung
dari peluncuran proses. Baris awal berasal dari pengukuran ulang tanpa
kompresi di basis #253.

| Mode | Durasi per percobaan (detik) | Payload peer (byte) |
|---|---|---|
| Light tanpa kompresi | 12,637 | 3.697.548 |
| Light dengan kompresi | 6,421 / 5,113 / 5,516 | 595.992 / 595.384 / 595.992 |
| Standar dengan kompresi | 50,648 / 51,044 / 49,215 | 597.172 / 597.172 / 595.501 |

Median payload Light turun 83,9%. Perhitungan ini hanya untuk pemulihan
checkpoint hilang hingga batch pertama. Trafik setelahnya, waktu unduh ZIP
dan performa WAN belum diukur. [Uji perangkat](MESH_FIELD.md).

### Dua relay aktif dan enam koneksi ditolak

```sh
.venv/bin/python scripts/verify_mesh_startup.py --archive ZIP --peer-only --dual --offline-seeds 6 --light
.venv/bin/python scripts/verify_mesh_startup.py --archive ZIP --peer-only --dual --offline-seeds 6
```

Dua proses dengan jurnal terpisah melayani rilis yang sama pada loopback.
Opsi --dual memerlukan dua sumber potongan. Untuk rilis kecil yang muat
dalam satu potongan, gunakan uji satu relay. Hasil Linux x64, tinggi 3.240,
3.386 frame, ZIP bertanda tangan lokal, direktori miner baru setiap kali.

| Mode | Launcher ke batch pertama (detik) | Payload A / B (byte) | Potongan A / B |
|---|---|---|---|
| Light | 6,121 / 5,731 / 6,017 | 352.314 / 246.351 | 1 / 1 |
| Standar | 47,796 | 352.771 / 246.468 | 1 / 1 |

Sebagai pembanding, satu relay aktif dan tujuh koneksi ditolak pada versi
yang sama memerlukan 595.992 byte untuk Light, 6,519 detik dalam satu
percobaan. Dua relay memakai 598.665 byte (tambahan 0,45%). Hitungan payload
mencakup pesan sinkronisasi yang dicatat listener. Header dan overhead
jaringan tidak termasuk. Audit latar sudah mulai, belum diukur sampai
selesai. Kedua proses memakai host yang sama. Bukti independensi operator
dan pengukuran WAN masih diperlukan.

### Koneksi terputus saat mengirim potongan kedua

```sh
.venv/bin/python scripts/verify_mesh_startup.py --archive ZIP --peer-only --dual --interrupt --offline-seeds 6 --light
.venv/bin/python scripts/verify_mesh_startup.py --archive ZIP --peer-only --dual --interrupt --offline-seeds 6
```

Hanya proses relay B pada fixture lokal yang menutup satu koneksi di
tengah respons HTTP. Penguji mensyaratkan dua potongan pada rilis ini.
Relay A harus melayani offset 0 lalu 262144, sedangkan B hanya menerima
permintaan offset 262144. Penguji juga memeriksa pin cache, enam tujuan
yang menolak koneksi, penanda awal audit dan batch mining pertama.

| Mode | Durasi launcher sampai batch (detik) | Payload peer total (byte) |
|---|---|---:|
| Light | 6,418 / 6,018 / 6,118 | 720.504 |
| Standar | 46,302 | 721.078 |

Setiap percobaan Linux x64 di atas kehilangan 121.839 byte isi respons
yang terputus. Hanya potongan kedua diulang, sehingga total Light bertambah
121.839 byte terhadap pengukuran dua relay tanpa gangguan. Uji ini tidak
mematikan proses relay atau memutus jaringan WAN. Perbedaan waktu antara
percobaan tidak menunjukkan bahwa gangguan mempercepat startup.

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

## Kapasitas startup baru tanpa kompresi (#68–69)

```sh
python3 scripts/startup_capacity.py --payload-bytes 3700000 --mbps 1000 --spread 86400
python3 scripts/startup_capacity.py --payload-bytes 3700000 --mbps 1000 --spread 60
```

Model ini memakai antrean FIFO satu jalur gabungan 1 Gbit/detik. Setiap
klien meminta 3,7 MB sekali, dibulatkan dari pengukuran peer lokal.
Waktu kedatangan acak seragam per detik dengan seed 230. Batas 60 detik
dihitung dari kedatangan masing-masing klien. P95 dibulatkan ke atas.

| Startup | Jendela | Puncak per detik | Transfer selesai ≤60 dtk | P95 transfer (dtk) |
|---:|---:|---:|---:|---:|
| 10.000 | 24 jam | 3 | 10.000 | 1 |
| 100.000 | 24 jam | 9 | 100.000 | 1 |
| 1.000.000 | 24 jam | 31 | 1.000.000 | 1 |
| 10.000 | 60 dtk | 197 | 2.522 | 225 |
| 100.000 | 60 dtk | 1.764 | 2.060 | 2.756 |
| 1.000.000 | 60 dtk | 17.024 | 2.027 | 28.064 |

Sejuta startup baru memerlukan sekitar 3,7 TB payload, rata-rata 343 Mbit/detik
selama sehari. Tidak termasuk overhead jaringan, waktu CPU, paket aplikasi,
batas per koneksi, audit lanjutan, kuota layanan, retry, atau lalu lintas
mining. Model mengasumsikan jalur dapat dipakai penuh. Hasil ini tidak
membuktikan kapasitas layanan gratis atau waktu siap mining. Ukur kapasitas
keluar relay independen sebelum merencanakan distribusi trafik.

### Proyeksi dengan kompresi

Dengan payload dibulatkan ke 600.000 byte, satu juta startup baru membutuhkan
sekitar 600 GB atau rata-rata 55,6 Mbit/detik bila tersebar sehari.
`python3 scripts/startup_capacity.py --payload-bytes 600000 --mbps 1000 --spread 60`
menghasilkan 12.500 dari sejuta transfer dalam batas 60 detik sejak
kedatangan masing-masing. Lonjakan serentak tetap memerlukan distribusi beban.

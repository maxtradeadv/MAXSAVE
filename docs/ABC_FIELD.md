# Bukti A, B dan C setelah PR #273

Lihat [riwayat](TRIAL_HISTORY.md) sebelum meminta uji perangkat.
Regresi lokal Linux lulus untuk 90 tes JavaScript mobile dan 46 tes Python
terpilih (storage_maintenance, journal_copy, mesh_audit_crash,
mesh_release_crash, mobile_mesh_package, monitor_distribution,
public_telemetry dan imac_telemetry). Status parsial tetap terbuka.

## A · #40, #42, #66, #67, #70

Contoh untuk direktori tujuan baru pada volume yang mendukung hard link.

```sh
python3 -B scripts/journal_copy.py ~/.maxsave-online/v2.sqlite3 ./backup-01
python3 -B scripts/journal_copy.py ./backup-01/snapshot.sqlite3 ./replay-01 \
  --restore-sha256 "$DIGEST" --verify-native ./maxsave-rx-light --expect-tip "$TIP"
```

Simpan nilai sha256 dari keluaran pertama secara terpisah dan gunakan sebagai
DIGEST. Isi TIP dengan ID blok lengkap dari jurnal terverifikasi pada saat
backup. Ambil nilai tersebut dari posisi snapshot yang sama saat memeriksa
jurnal yang masih bertambah. Gunakan engine lokal yang sudah diverifikasi
dan salinan sendiri yang tepercaya. Lindungi direktori
dengan izin sistem berkas privat. SQLite backup mencakup WAL yang sudah
commit. Pemeriksaan integritas, urutan dan referensi outbox dilakukan sebelum
publikasi. Salinan tidak mencakup kunci, guard, checkpoint atau basis audit.
Opsi `--verify-native` menjalankan replay terisolasi seluruh jurnal sebelum
publikasi dan dapat memakan waktu. Keluaran mencantumkan tinggi dan tip hasil
replay. Opsi `--expect-tip` mewajibkan tip yang cocok. Periksa guard sebelum
memakai salinan untuk pemulihan.
Jangan menimpa direktori aktif atau mengirim ulang outbox dari salinan.
Sesudah interupsi gunakan tujuan baru. Cakupan penulis lain dan kegagalan
daya fisik masih terbuka.

### Simulasi durability 7 dan 30 hari

```sh
python3 -B -m unittest discover -s tests -p test_storage_durability.py
```

Jam simulasi maju enam jam per langkah. Setiap menit menambah satu baris
jurnal, satu bukti cache dan satu tanda terima yang sudah boleh dibuang.
SQLite, penguncian, pemangkasan, pengukuran file, backup dan restore berjalan
di direktori sementara. Tiga jadwal berurutan melewati pemangkasan karena
penulis aktif. Jadwal berikutnya mengejar tunggakan dengan batas 1.000 baris
per tabel per putaran. Cache berakhir dengan 10.000 bukti terbaru.

| Durasi simulasi | Sampel | Baris jurnal akhir | Cache akhir | Puncak total terukur |
|---|---:|---:|---:|---:|
| 7 hari | 29 | 10.081 | 1.777.664 byte | 4.763.648 byte |
| 30 hari | 121 | 43.201 | 1.777.664 byte | 14.286.848 byte |

Kedua salinan lolos pemeriksaan SQLite dan checksum saat restore. Satu
blok tertunda dan tanda terima terkait tetap ada pada masing-masing skenario.
Baris memakai payload sintetis berukuran tetap. Angka disk berlaku untuk
beban ini. Tes pemulihan proses terhenti tetap dijalankan terpisah dari
simulasi jadwal.

## B · #45–52

Untuk package-mesh.py tambahkan satu --operator per --gateway menurut
urutan, misalnya --operator tim_a --operator tim_a --operator tim_b.
Label lokal membantu memilih jalur cadangan. Label tidak membuktikan
independensi. Uji paket menggunakan dua origin simulasi tanpa layanan pusat.
Uji lain mencakup 410 setelah handshake, reset cursor, penghentian tab lama,
pembatalan validasi dan cabang samping pada delapan frame terakhir.
Pemeriksaan RTC tetap terpisah dari chain aktif. Ukur penggunaan data
dan baterai, perpindahan gateway saat resume serta RTC antarperangkat
di paket mandiri sebelum menutup butir ini.

## C · #53, #57–59

```sh
node scripts/monitor_relays.mjs --hourly-cache https://mobile.maxsave.workers.dev/telemetry/v1
node scripts/monitor_relays.mjs --operators=tim_a,tim_b --min-operators=2 --max-milli-hs=100000 "$BASE_A" "$BASE_B"
```

Untuk ringkasan satu wallet tanpa mengirim alamat ke relay, isi
`PUBLIC_WALLET` dengan alamat publik 64 digit heksadesimal huruf kecil
lalu gunakan mode lokal.

```sh
printf '%s\n' "$PUBLIC_WALLET" | node scripts/monitor_relays.mjs \
  --hourly-cache --wallet-stdin "$BASE_A" "$BASE_B"
```

Permintaan tetap memakai snapshot publik yang sama. Setelah memverifikasi
laporan dan menyelesaikan konflik pada seluruh sampel, CLI memfilter wallet
secara lokal. Keluaran `scope: "sampled-wallet"` hanya menghitung laporan
yang terlihat di halaman pertama. Jumlah penolakan dan konflik tetap
merujuk seluruh sampel. Relay tetap dapat melihat IP koneksi.

BASE_A dan BASE_B adalah URL HTTPS yang berakhir /telemetry/v1.
CLI hanya mengambil halaman publik pertama, maksimal 20 laporan per URL.
Tidak mengirim kueri wallet atau identitas. Operator tetap melihat IP.
Batas contoh hanya untuk penyaringan lokal. Angka mentah tetap tersedia.
Salinan laporan terbaru dari label sama dihitung sekali. Kesepakatan
salinan tidak membuktikan laju hash atau ketahanan Sybil.
Default toleransi waktu snapshot 300 detik. --hourly-cache juga menerima
snapshot yang lebih lama dalam jam UTC berjalan sesuai cache bridge,
ditandai cachedOverFiveMinutes. Batas aktif 76 menit memakai waktu laporan.
Uji baca satu sumber publik menemukan 3 identitas, 2 aktif, 2735 mH/s aktif,
tanpa konflik. Belum membuktikan cakupan seluruh jaringan, privasi IP
atau operasi mandiri lewat operator independen.


### Monitor web dengan filter lokal

Buka `/monitor/#wallet-local` pada paket mandiri atau situs yang sudah
memuat perubahan ini. Masukkan alamat wallet publik. Browser meminta
halaman pertama snapshot publik dari hingga empat relay yang dikonfigurasi.
Browser memverifikasi tanda tangan, memilih laporan terbaru, membuang
konflik dan menghitung identitas sekali sebelum menyaring wallet. Mode
lokal tidak mengirim alamat wallet atau identitas yang dipilih, dan
tidak menyimpan pilihan wallet. IP koneksi tetap terlihat oleh relay.

Mode ini hanya menunjukkan perangkat yang teramati pada sampel. Riwayat
wallet dan grafik per perangkat tidak diminta. Statistik umum tetap
tersedia melalui jalur biasa. Tampilan standar tetap dapat dibuka melalui
`/monitor/` untuk pengguna yang membutuhkan riwayat wallet.

Tes browser memakai dua origin HTTP loopback. Keduanya menyajikan satu
laporan yang sama dan satu identitas tambahan. Monitor menampilkan dua
identitas. Ketika origin pertama mengembalikan HTTP 503, data dari
origin kedua tetap tampil dengan cakupan sampel 1/2. Ini menguji
agregasi dan fallback dalam staging. Penyebaran antaroperator di internet
masih bergantung pada relay yang menyediakan telemetri.


### Interupsi transaksi jurnal

Uji subprocess membuka jurnal uji SQLite dan menghentikan proses
sebelum commit serta setelah operasi selesai. Lima operasi mencakup
penambahan blok dengan outbox, cursor peer, prefix Coin, pengakuan peer,
dan finalisasi pengiriman. Setiap database dibuka ulang, diperiksa
integritasnya dan dibandingkan dengan kondisi yang semestinya.
Operasi yang terpotong kemudian dijalankan ulang. Uji ini memakai
fixture proof dan mengukur konsistensi penyimpanan jurnal.

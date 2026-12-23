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

## Pembagian beban menurut operator (opsional)

Jika pemilik setiap relay sudah diketahui, buat `operators.json` lokal.
Gunakan hostname huruf kecil tanpa port sebagai kunci. Semua hostname seed
harus tercakup tepat sekali. Gunakan label yang sama untuk beberapa hostname
milik operator yang sama. Label terdiri dari 1–32 huruf kecil ASCII, angka,
garis bawah atau tanda hubung.

```json
{"a.example":"kelompok-a","b.example":"kelompok-b"}
```

```sh
python -B scripts/mesh_field.py --seeds seeds.json --peer-operators operators.json
```

Tambahkan `--peer-operators operators.json` pada perintah miner di bawah
untuk memakai pembagian ini. Saat pemulihan checkpoint, launcher mengacak
urutan kelompok dan alamat di dalam setiap kelompok. Satu kelompok mendapat
satu giliran per putaran pengambilan potongan terkompresi. Bila gagal, alamat
lain di kelompok tersebut boleh mencoba offset yang sama. Ukuran potongan
terakhir dapat lebih kecil. Tanpa berkas ini, urutan URL semula tetap berlaku.

Label hanya dipakai untuk penjadwalan lokal. Label tidak menambahkan peer,
mengubah validasi, atau membuktikan bahwa para operator independen. Jika
checkpoint dipulihkan dari jaringan, ringkasan menampilkan release_sources
dan, bila peta diberikan, release_operator_labels. Keduanya hanya menghitung
sumber data yang lolos verifikasi akhir, tanpa URL maupun nama kelompok.
Tidak adanya metrik ini saat cache digunakan adalah normal.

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

## Lembar hasil per percobaan

Gunakan satu baris per percobaan, termasuk saat gagal. Ulangi pada commit
yang sama di iMac, Windows dan MacBook yang didukung.

| Perangkat | Mode | Cache awal | Label sumber terpakai | Selaras (s) | Batch (s) | Audit cocok di blok | Pemulihan terlama (s) | Hasil |
|---|---|---|---|---|---|---|---|---|
| iMac | | | | | | | | |
| Windows | | | | | | | | |
| MacBook | | | | | | | | |

Catat waktu berdasarkan metrik internal yang sama. Gunakan kolom label
untuk jumlah saja. Untuk gangguan transfer yang dapat diulang tanpa
mengganggu operator, gunakan simulasi dua relay di OFFLINE_RECOVERY.md.

## Bandingkan hasil antarperangkat

Gunakan versi kode yang sama dan satu log baru per sesi. Jalankan perintah
pertama di tiap perangkat dengan label dan nama berkas yang sesuai.
Gunakan Terminal macOS atau cmd.exe Windows agar hasil pengalihan berupa UTF-8.
Kumpulkan hanya JSON di satu komputer dan jalankan perintah kedua.

```sh
python -B scripts/mesh_field.py --log trial.log --device imac > imac-1.json
python -B scripts/mesh_field.py --compare imac-1.json windows-1.json macbook-1.json
```

Label tersedia `imac`, `windows`, `macbook` dan `linux`. Ulangi minimal tiga
kali per konfigurasi dan sertakan seluruh nama berkas, termasuk sesi gagal.
ID acak per peluncuran mencegah penghitungan ganda. Log lama tanpa ID
tetap bisa dibaca dengan `--log` saja. Catat kegagalan sebelum ID muncul
secara manual. Periksa kode keluar sebelum membagikan JSON. Kegagalan audit
menghasilkan JSON dengan kode keluar 1. Input tidak valid menghasilkan kode 2.

Kelompok dipisahkan berdasarkan label, mode ringan, jumlah thread, keberadaan
jurnal saat mulai dan opsi pemulihan. Jurnal yang tidak ditemukan belum
membuktikan seluruh cache kosong. Bandingkan `within_60s` terhadap `sessions`.
Angka ini menggunakan waktu internal sampai batch pertama dan mengecualikan
kegagalan audit yang teramati. Median mencakup semua sesi yang mencapai batch.
`incomplete` menghitung sesi tanpa batch. `audit_before_batch` menghitung
audit yang dimulai sebelum batch. Hanya `audit_matches` yang menghitung
kecocokan yang tercatat tanpa kegagalan. Label dan hasil berasal dari
laporan lokal yang tidak diautentikasi.

## Mengukur waktu mining sampai audit rilis selesai

Dengan `--mesh-metrics`, sesi baru mencatat durasi dan jumlah hash setiap
jendela lengkap (minimal 60 detik). Perintah `--log` di atas menyertakan
`audit_profile` jika tersedia. Periksa `audit_match_height` di dalam profil.
Nilai null berarti belum ada kecocokan untuk target audit pertama.
Laporan parsial tidak membuktikan audit selesai. Jika validasi gagal,
profil tidak dilaporkan dan sesi harus dihentikan.

`effective_hs` membagi total hash dengan durasi semua jendela lengkap.
`active_hs` memakai total waktu di dalam panggilan mining saja.
`active_fraction` adalah rasio kedua laju itu ketika ada percobaan hash.
`at_least_90_percent` memakai angka sebelum pembulatan. Rasio ini mengukur
porsi waktu mining termasuk penantian di dalam panggilan mining. Untuk
menilai dampak kompetisi CPU dengan audit, perlu pembanding H/s terpisah
pada perangkat sama. Durasi startup dan sisa jendela terakhir dikecualikan.
Profil sesi lapangan bisa mencakup jeda audit atau lanjutan audit lama.

### Uji terisolasi tanpa akses layanan resmi

Gunakan mesin POSIX x64 yang didukung, arsip resmi, daya stabil, serta
ruang dan memori yang cukup. Tes ini menjalankan CPU miner dan verifikasi
native pada data sementara. Batas waktu default audit penuh tiga jam.

```sh
python -B scripts/verify_mesh_startup.py --archive PATH_ZIP --peer-only --dual --interrupt --offline-seeds 6 --light --full-audit
```

Mode ini memerlukan audit dari nol sampai tinggi rilis, kecocokan state
dan minimal satu jendela lengkap berisi hash. Tanpa `--full-audit` tes
tetap berhenti pada batch pertama. Bandingkan `launcher_to_batch_s` dan
`launcher_to_match_s` secara terpisah. Payload pada mode penuh mencakup
seluruh sesi. Kedua peer merupakan proses lokal di mesin yang sama tanpa
bukti independensi operator. Pembatasan loopback berlaku pada koneksi
Python launcher. Tes tidak mengubah jurnal produksi.

### Pencarian relay dan iklan LAN

Desktop online memakai CommunityDiscovery otomatis. Pada desktop mandiri,
gunakan `--gossip` dengan seed independen untuk bertukar petunjuk peer
publik. Untuk LAN tepercaya, pasang `zeroconf==0.132.2` pada kedua perangkat.
Operator yang **sudah** menjalankan relay HTTPS di port 8443 dapat menjalankan
contoh ini dengan nama sertifikat dan alamat antarmuka lokal miliknya.

```sh
python scripts/announce_lan.py --host maxsave-rumah.local --interface 192.168.1.42
```

Alat memeriksa status dan sertifikat pada IP lokal sebelum mengiklankan
layanan dan setiap 60 detik. Kegagalan menghentikan iklan. Ctrl+C untuk
berhenti. Nama dan IP terlihat di LAN. Tidak ada pembukaan port, instalasi
sertifikat atau publikasi direktori internet. Miner kedua harus mempercayai
sertifikat dan bisa meresolusi nama mDNS. Gunakan `--browse-lan` saat startup
untuk mencari hingga dua layanan atau `--lan` untuk maxsave.local.
Masih diperlukan paket engine terverifikasi dan checkpoint lokal atau
`--recover-release` dengan sumber yang sesuai. Hasil DNS-SD hanya petunjuk.

### Pengukuran tambahan

- Tambahkan `--compare-after` pada uji audit penuh Linux. Jendela saat
  audit berakhir dibuang. Lima jendela lengkap berikutnya menjadi acuan.
  `throughput_ratio` membandingkan H/s efektif selama audit dengan sesudahnya.
  Perbandingan berurutan pada mesin yang sama dapat dipengaruhi beban host.
- Operator monitor dapat memakai Node 22+ untuk mengambil halaman publik
  pertama dari satu hingga empat basis HTTPS secara paralel. Setiap relay
  melihat IP pemanggil. Tidak ada pencarian wallet atau identitas. Angka
  hanya mencakup laporan bertanda tangan yang terlihat dalam retensi 72 jam,
  maksimum 20 per halaman. Identitas ganda dihitung sekali dan konflik pada
  waktu terbaru dikeluarkan. Tanda tangan tidak membuktikan H/s atau jumlah
  orang. Hasil null berarti tidak ada sumber yang dapat dibaca.
- Catat pertumbuhan jurnal dan cache selama 7 atau 30 hari. Biarkan proses
  berjalan. Default hanya membaca ukuran file setiap 24 jam. Sampel awal
  diikuti satu per interval sepanjang proses hidup. Gunakan file baru per sesi.
  Tambahkan `--scheduled --apply` hanya bila ingin memangkas maksimal 1.000
  baris lama per tabel per interval. Penulis aktif menyebabkan status busy.
  Jadwal berhenti saat proses ditutup. Tidak ada tugas sistem yang dipasang.

```sh
node scripts/monitor_relays.mjs https://mobile.maxsave.workers.dev/telemetry/v1
python scripts/prune_miner.py --root ~/.maxsave-online --days 7 > disk7.jsonl
python scripts/storage_trend.py < disk7.jsonl
```

### Jurnal lama setelah pembaruan

Dengan peer mandiri dan `--recover-release`, launcher mencoba checkpoint
lokal terautentikasi terlebih dahulu. Jika tidak dapat digunakan, bagian awal
jurnal yang identik dengan rilis terverifikasi dapat dipulihkan dari paket
atau cache. Log `verified local release prefix sequence` menunjukkan batasnya.
Mulai baris pertama yang tidak cocok, replay biasa tetap wajib sebelum mining.
`local journal replay` menghitung urutan lokal, bukan tinggi blok atau progres
audit latar belakang. Gunakan `first_batch_s` untuk menilai waktu startup.
Jangan hapus jurnal atau outbox untuk memaksa startup baru.

### Pergantian relay pada jurnal terisi

Pada uji MacBook Intel satu thread ringan ke iMac melalui Tailscale,
jurnal lokal siap dalam 30,08 detik di tinggi 3278. Peer pertama cocok
pada 283,974 detik dan batch pertama pada 291,669 detik (PR #267).
Audit latar belakang dimulai dari 0/3278. Satu peer yang cocok menghasilkan
status limited. Sesi ini belum membuktikan keragaman operator atau audit selesai.

Launcher kini juga memeriksa batas rilis pada jurnal terisi bila URL baru
belum punya progres dan checkpoint aktif. Petunjuk pin, awalan lokal lengkap,
cabang dan baris batas harus cocok. Progres URL lain tidak disalin.
Untuk satu peer lama yang maju 64 baris per putaran, launcher dapat langsung
melanjutkan sampai delapan putaran awal sebelum kembali ke jeda biasa.
Setelah empat detik tidak ada putaran tambahan dalam kelompok itu. Durasi
permintaan yang sudah dimulai tetap mengikuti batas waktu transport.
Semua baris tetap diperiksa. Catat hasil URL baru terpisah dari restart dengan
cursor tersimpan. Jangan menghapus progres untuk mengulang uji.

### Tampilan Terminal

Saat dijalankan langsung di Terminal, launcher menampilkan waktu lokal
hingga milidetik. Baris `net` mencatat koneksi dan keselarasan peer,
`miner` mencatat batch pertama, kecepatan dan rincian profil. Pengalihan
ke file atau pipe mempertahankan baris JSON `[mesh]` untuk analisis trial.

### Jurnal lama dan relay dengan urutan berbeda

Dengan `--recover-release` pada mesh desktop, miner bisa memajukan jurnal
lama ke checkpoint rilis lokal jika tip lama merupakan leluhur checkpoint
dan relay mengonfirmasi cabang itu. Miner memvalidasi blok sesudah checkpoint
sampai tip aktif cocok. Setelah satu putaran halaman jurnal berhasil, log
`tip tervalidasi · pemeriksaan jurnal peer berlanjut` menandakan mining
dapat dimulai sambil melanjutkan pemeriksaan jurnal di sela mining. Audit
historis berjalan terpisah. Satu relay tetap berstatus `limited`.

Pada simulasi Linux dengan engine resmi dan relay lokal, jurnal di height
3090 dan cursor 64 mencapai checkpoint 3240 lalu memvalidasi 38 blok
sampai height 3278. Batch pertama tercatat 13,54 detik sejak peluncuran
dengan cursor 127. Ukur lagi pada jaringan dan perangkat sebenarnya.
Jangan menghapus database atau memajukan cursor secara manual.

### Monitor publik opsional

Tambahkan `--public-monitor` ke perintah mesh untuk sesi yang ingin
ditampilkan di https://mobile.maxsave.workers.dev/monitor. Tanpa opsi
ini, mesh tidak mengirim laporan publik. `--mesh-metrics` hanya mencatat
metrik lokal. Gunakan nama opsi lengkap pada launcher ini.

Relay monitor Cloudflare menerima alamat wallet publik, identitas perangkat
pseudonim yang persisten, jenis perangkat dan hashrate. Operator dapat
melihat IP pengirim. Laporan pertama baru ditawarkan setelah 60 detik
mining. Pesan `public mining monitor reporter ready` menandakan pelapor
lokal siap. Periksa wallet di monitor untuk memastikan laporan diterima.
Jika monitor gagal, mining tetap memakai peer yang dikonfigurasi.
Untuk uji tanpa Cloudflare, hilangkan `--public-monitor`.

### Trial telemetri komunitas (#53, #59)

Dari terminal kedua, jalankan dengan Python venv tanpa menghentikan miner.

```sh
python -B scripts/monitor_field.py https://mobile.maxsave.workers.dev
curl -fsS --max-time 15 'https://mobile.maxsave.workers.dev/telemetry/v1/snapshot?limit=20' | python -B scripts/monitor_field.py --stdin
```

Pilih satu perintah. Mode langsung memakai DNS publik dan TLS tanpa proxy.
Mode stdin untuk lingkungan dengan proxy tepercaya. Perintah hanya membaca
halaman publik pertama, maksimal 20 laporan per sumber. Mode langsung
menerima hingga empat origin HTTPS. Tidak ada pencarian wallet. Operator
dapat melihat IP pemanggil. Bandingkan active dan active_milli_hs pada
menit yang sama. Hanya laporan bertanda tangan berumur hingga 76 menit
masuk ke angka aktif. signed_observed mencakup 72 jam. Nilai null berarti
sumber tidak terbaca. Laporan H/s berasal dari perangkat. Pengamatan ini
tidak mengukur seluruh jaringan maupun mengonfirmasi independensi operator.

Pada sesi mesh berikutnya, hanya jika punya operator tepercaya, sertakan
`--public-monitor` dan ulangi `--monitor-relay https://host.example` untuk
1–4 origin. Alternatifnya gunakan `--monitor-directory relays.json`
berisi array lokal 1–256 origin HTTPS berbeda tanpa path (port 443 atau
8443). Daftar menggantikan tujuan bawaan. Monitor resmi mungkin tidak
menampilkan perangkat ini. Setiap operator tujuan dapat melihat IP dan
laporan publik termasuk alamat wallet. Jangan gunakan alamat peer blok.
Pilih hanya relay yang mendukung protokol telemetri v1. Layanan HTTP
loopback untuk tes harus tetap lokal.

Desktop memilih maksimal empat kandidat secara stabil per identitas
dengan 128 titik per origin pada cincin hash. Seleksi deskriptor tetap
memeriksa kecocokan shard dan mengirim hingga dua salinan dengan kunci
relay berbeda. Kandidat yang gagal tidak memicu pencarian di luar empat
tujuan tersebut. Jika semua gagal, mining tetap memakai peer semula.
Kunci berbeda tidak membuktikan operator berbeda. Tidak ada perubahan
pada rute penambang yang tidak memilih daftar. Bridge iMac perlu diperbarui
terpisah untuk menyamakan jumlah aktif API dengan batas 76 menit di web.

### Kapasitas offline (#68, #69)

`python -B scripts/monitor_capacity.py --devices 1000000 --relays 128 --mbps 100`
memakai identitas sintetis, empat kandidat kompatibel, dua salinan per jam
dan satu descriptor per kandidat per jam. Per salinan ada satu challenge dan
satu submit. Tanpa retry, pembacaan monitor, atau churn selama retensi 72 jam.
Angka permintaan menghitung operasi HTTP klien. Tidak mengukur biaya penyedia.

| Perangkat | Identitas maksimum per relay | Permintaan maksimum per relay per hari | Transfer selesai ≤60 dtk saat startup tersebar 60 dtk |
|---|---|---|---|
| 10.000 | 193 | 18.000 | 1.426 |
| 100.000 | 1.778 | 170.760 | 1.258 |
| 1.000.000 | 17.318 | 1.664.976 | 1.258 |

Kolom transfer memakai model FIFO terpisah pada satu link 100 Mbps,
595.992 byte per pemulihan checkpoint Light dari OFFLINE_RECOVERY.md.
Jika tersebar acak 24 jam semua transfer simulasi selesai dalam 60 detik.
Model tidak memasukkan instalasi, latensi, CPU, validasi dan sinkronisasi
lanjutan. Hasil belum membuktikan kapasitas produksi atau kuota gratis.

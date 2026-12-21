# Operasi arsip lokal dan checkpoint MAXSAVE

## 1. Layanan macOS

Gunakan pengguna biasa yang menjalankan relay. Simpan direktori arsip
terpisah dari miner. Pastikan API lokal tersedia dan executable RandomX
sudah diverifikasi. Jalankan perintah dari root repositori. Hentikan
hanya follower manual dan watcher kandidat lama dengan Ctrl+C sebelum
beralih. Biarkan relay utama berjalan. Jangan hapus data lama.

```sh
curl -fsS http://127.0.0.1:18444/api/v2/status
.venv/bin/python -m pip install -r requirements-rolling.txt
.venv/bin/python scripts/archive_service.py run
```

Periksa tinggi awal. Hentikan uji dengan Ctrl+C. Pilih salah satu mode
berikut. Jangan memasang dua layanan untuk direktori yang sama.

### Otomatis setelah pengguna login

```sh
.venv/bin/python scripts/archive_service.py install
.venv/bin/python scripts/archive_service.py install --publisher
.venv/bin/python scripts/archive_service.py status
.venv/bin/python scripts/archive_service.py status --publisher
tail -n 10 ~/.maxsave-archive/archive.log
```

LaunchAgent berjalan dalam sesi pengguna. Untuk melepasnya, jalankan
`remove` dan `remove --publisher` sebagai pengganti `status`. Data tetap ada.
Pindah lokasi repositori atau virtualenv memerlukan pemasangan ulang.

### Otomatis saat boot tanpa menunggu login

Buat dua LaunchDaemon bila sistem harus pulih setelah listrik kembali.
FileVault mungkin perlu dibuka sebelum macOS bisa boot. Komputer juga
harus dikonfigurasi untuk hidup kembali dan relay lokal perlu berjalan.
Gunakan instalasi ini hanya pada mesin yang dikelola sendiri. Buat berkas
sebagai pengguna biasa. Periksa bahwa UserName adalah akun relay,
ProgramArguments menunjuk ke Python dan repositori yang benar, dan label
belum dipakai layanan lain. Jangan menjalankan Python sebagai root.

```sh
.venv/bin/python scripts/archive_service.py boot-plist > work.maxsave.archive.plist
.venv/bin/python scripts/archive_service.py boot-plist --publisher > work.maxsave.archive.publisher.plist
plutil -p work.maxsave.archive.plist
plutil -p work.maxsave.archive.publisher.plist
```

Setelah memeriksa kedua berkas, administrator dapat memasang job sistem.
Jangan menimpa konfigurasi yang sudah ada.

```sh
for job in work.maxsave.archive work.maxsave.archive.publisher
do
  dest="/Library/LaunchDaemons/$job.plist"
  test ! -e "$dest" && plutil -lint "$job.plist" &&
    sudo install -o root -g wheel -m 644 "$job.plist" "$dest" &&
    sudo launchctl bootstrap system "$dest"
done
sudo launchctl print system/work.maxsave.archive
sudo launchctl print system/work.maxsave.archive.publisher
```

Untuk melepas job boot, gunakan `sudo launchctl bootout system/<label>`,
lalu pindahkan plist terkait dari /Library/LaunchDaemons. Periksa
`archive-error.log` dan `publisher-error.log` di direktori arsip bila gagal.

## 2. Log dan pemulihan

Layanan baru mengambil maksimal 16 halaman dari loopback per putaran
dan menunggu 60 detik. Log mencatat awal, perubahan tip, gangguan, dan
pemulihan. Status identik tidak dicetak berulang. Perintah lama
`archive_node.py watch` tetap memiliki keluaran lama. Layanan memegang
kunci penulis yang sama dan memakai sidik jari verifier yang sama seperti
PR 228. Tidak ada migrasi rahasia atau penyalinan kunci.

## 3. Publikasi

Follower menulis ledger setiap kelipatan 60 ke
`public-rolling/ledger-latest.bin`. Layanan membandingkannya dengan slot
kandidat lokal, bukti HMAC dan leluhur aktif. File hilang atau rusak
dibangun ulang secara atomik dari kandidat sah. Agar dapat melayani
potongan ke peer, peer native perlu berjalan dengan `--rolling-dir` yang
menunjuk ke public-rolling. Jangan mengekspos direktori arsip privat.

Job publisher terpisah memanggil perintah berikut setiap 600 detik.
Jalankan hanya pada mesin persiapan rilis. Saat belum waktunya, proses
keluar tanpa verifikasi RandomX dan tidak mengubah file kandidat.

```sh
.venv/bin/python scripts/advance_mining_release.py --via-mobile --native ./maxsave-rx-light --publish-dir "$HOME/.maxsave-archive/release-candidates"
```

Saat siap, kedua urutan relay harus cocok. Pembuat mengulang verifikasi
native penuh dan menerbitkan hanya penerus kandidat sebelumnya ke
`candidate-latest.json` di direktori tersebut. File ini bersifat lokal.
Batas Coin 4.096 entri, batas ukuran rilis dan persyaratan ekstensi linear
masih berlaku. Fork memerlukan peninjauan. Proses ini tidak menerbitkan
rilis aplikasi atau mengubah pin kepercayaan secara otomatis.
Lihat [audit rilis](MINING_CHECKPOINT.md).

## 4. Pemangkasan aman

Hentikan miner saat pemeliharaan dan simpan cadangan. Gunakan direktori
miner yang berisi v2.sqlite3. Tanpa --apply hanya menghitung.

```sh
.venv/bin/python scripts/prune_miner.py --root "$HOME/.maxsave-online"
.venv/bin/python scripts/prune_miner.py --root "$HOME/.maxsave-online" --apply --compact
```

Kunci penulis wajib saat menghapus. Pemangkasan hanya membuang tanda
terima yang sudah tidak terkait antrean dan cache proof di luar 10.000
entri terbaru menurut rowid. Cache miss memicu verifikasi ulang. SQLite
VACUUM opsional memerlukan ruang sementara. Transaksi per database
terpisah. Jika kompaksi gagal, penghapusan yang sudah commit tetap berlaku.

### Pemeliharaan terjadwal dan pengukuran

Mode ini hanya berjalan sekali per pemanggilan. Tidak ada perubahan pada
startup miner. Sesudah membuat cadangan, periksa kandidat dahulu dengan
miner berhenti. Untuk pemeliharaan berkala, jadwalkan perintah kedua pada
waktu miner biasanya berhenti dengan jalur absolut ke Python dan skrip.

```sh
.venv/bin/python scripts/prune_miner.py --root "$HOME/.maxsave-online" --scheduled --report
.venv/bin/python scripts/prune_miner.py --root "$HOME/.maxsave-online" --scheduled --apply --report
```

Setiap putaran membatasi penghapusan sampai 1.000 tanda terima usang dan
1.000 proof lama. Batas ini tidak membatasi waktu pemeriksaan integritas.
Mode terjadwal menolak VACUUM dan memeriksa ruang kosong minimal 128 MiB
sebelum menulis setiap database. Ruang ini bukan jaminan cukup. Jika kunci
wallet dipegang miner, hasil apply adalah `busy` tanpa penghapusan. Jika
terputus, ulangi putaran saat miner berhenti. SQLite dapat memerlukan akses
tulis untuk memulihkan jurnal. Hentikan pemeliharaan jika integritas gagal.
Jangan menghapus berkas WAL atau jurnal secara manual.

Untuk tren, ambil sampel berkala dari satu direktori miner, misalnya setiap
jam selama 7 lalu 30 hari. Perintah pertama dapat berjalan saat miner aktif
karena hanya membaca ukuran file. Simpan keluaran per miner secara terpisah.

```sh
.venv/bin/python scripts/prune_miner.py --root "$HOME/.maxsave-online" --sample >> storage.jsonl
.venv/bin/python scripts/storage_trend.py < storage.jsonl
```

Ringkasan menghitung selisih ukuran, puncak sampel dan ruang kosong minimum.
Ukuran mencakup jurnal v2, cache proof dan berkas pendamping SQLite. Sampel
tidak atomik, tidak mencakup seluruh arsip, dan dapat melewatkan puncak
antarwaktu. Penghapusan biasanya menyisakan halaman untuk dipakai ulang.

Data blok, fork, cursor, wallet dan outbox dipertahankan. lab_blocks
masih diperlukan untuk membangun indeks ulang, menyajikan cabang dan
audit. Jangan menghapus blok mentah berdasarkan tinggi semata.

## 5. Desain snapshot dinamis tanpa operator

Perangkat baru memulai dari rilis yang dipin. Verifier membuat jurnal
sementara lalu menghitung ledger sendiri dari semua blok tambahan lewat
aturan yang sama, termasuk kerja kumulatif dan transaksi. Dari berkas
luar hanya ukuran dan tinggi digunakan untuk membatasi pekerjaan. Isi
ledger dibandingkan byte demi byte setelah perhitungan. Batas default
10.000 blok tambahan. Verifikasi berikut memakai relay loopback.

```sh
.venv/bin/python scripts/verify_dynamic_snapshot.py "$HOME/.maxsave-archive/public-rolling/ledger-latest.bin" --native ./maxsave-rx-light
```

Gunakan --via-mobile atau --peer URL untuk alternatif. Blok yang tidak
menyambung, proof invalid, respons terpotong atau ledger berbeda membuat
verifikasi gagal. Keberhasilan membuktikan kesamaan dengan jalur yang
diperiksa, bukan bahwa peer menunjukkan jalur terkuat atau terbaru.
Alat ini tidak menulis state miner. Miner tetap memilih rantai berdasarkan
kerja valid. Node dengan bukti audit lokal dapat memakai restore-audit.

Untuk melompati seluruh suffix tanpa pin tambahan, protokol memerlukan
bukti transisi state independen atau asumsi kepercayaan lain. Header saat
ini mengikat payload. Digest ledger yang disediakan relay tidak membuktikan
semua saldo. Jumlah peer tidak pernah menggantikan validasi. Integrasi
langsung state arbitrer ke miner tidak diaktifkan.

## 6. Pemulihan setelah jaringan berhenti

```sh
python -m unittest discover -s tests -p test_archive_operations.py
```

Uji deterministik meniru jaringan tidak tersedia, restart setelah 24 jam,
satu miner aktif lagi, penyesuaian target berikutnya dan antrean pengiriman
setelah restart. Backend proof pengujian dipakai untuk blok sintetis.
Tidak ada penulisan ke jaringan produksi. Waktu offline saja tidak mengubah
target pertama. Penyesuaian berikutnya bergantung pada riwayat timestamp
blok yang diterima. Tidak ada jaminan satu blok per menit.

## Pemeriksaan progres dan waktu mining

Dari root MAXSAVE gunakan terminal kedua saat miner aktif. Perintah ini membaca
checkpoint tersimpan pada perangkat itu dan memverifikasi MAC pada salinan privat.
Progres yang belum disimpan belum terlihat. Periksa kembali setelah 60 blok audit.

```sh
.venv/bin/python scripts/check_progress.py miner
```

Khusus iMac dengan LaunchAgent pengguna standar, jalankan sekali setelah
memperbarui source. Pastikan ruang kosong cukup untuk salinan seluruh arsip.

```sh
.venv/bin/python scripts/upgrade_archive_agent.py
.venv/bin/python scripts/check_progress.py archive
```

Alat pertama menguji migrasi pada salinan, menghentikan follower saja, mencadangkan
direktori ke folder privat di home, memuat ulang LaunchAgent, lalu menunggu log
baru dan memeriksa autentikasi progres serta receipt. Relay dan miner tetap berjalan.
Jaga kerahasiaan backup karena berisi kunci lokal. Jika backup gagal setelah bootout,
follower tetap berhenti. Perbaiki penyebabnya dan buat backup privat saat follower
berhenti sebelum menjalankan ulang dengan perintah berikut.

```sh
launchctl bootstrap "gui/$(id -u)" "$HOME/Library/LaunchAgents/work.maxsave.archive.plist"
```

Untuk mengukur jeda pada sesi mining berikutnya, gunakan perintah ini sebagai
pengganti peluncur standar untuk konfigurasi cloud satu thread. Jangan menjalankan
dua miner pada direktori yang sama. Tambahkan --light untuk mode hemat memori.

```sh
.venv/bin/python scripts/profile_miner.py --mine ALAMAT_WALLET_PUBLIK --threads 1
```

Setiap minimal 60 detik sejak batch pertama, baris [profil] membandingkan hash
per detik riil dengan hash per detik batch. Waktu sync mencakup validasi blok
dan komunikasi relay. Transaksi mencakup pengambilan paket. Kirim mencakup
antrean pengiriman. Lain mencakup penggantian job dan pemrosesan lokal.
Jika batch terputus, hitungan hanya mencakup batch yang mengembalikan hasil.
Pengukuran ini tidak mengubah telemetri maupun frekuensi polling.

## 5. Salinan checkpoint pada volume terpisah

`scripts/archive_guard.py` adalah alat opsional di luar LaunchAgent. Tidak
mengubah database sumber, memulai miner, atau membuka port. Gunakan setelah
memeriksa bahwa arsip lokal benar dan punya kandidat pada batas 60 blok.
Siapkan direktori privat pada volume independen yang mendukung hard link,
penguncian SQLite dan sinkronisasi disk. Gunakan filesystem lokal seperti
APFS atau NTFS. Jangan menaruh database ini di folder sinkronisasi cloud.

Contoh menggunakan direktori yang sudah ada. Periksa titik mount sebelum
inisialisasi. Jalankan init hanya sekali. Watch memeriksa setiap lima menit
dan hanya menulis saat checkpoint maju.

```sh
GUARD="/Volumes/BackupMSV/private-guard"
.venv/bin/python scripts/archive_guard.py init --guard "$GUARD" --native ./maxsave-rx-light
.venv/bin/python scripts/archive_guard.py watch --guard "$GUARD" --native ./maxsave-rx-light
```

Gunakan `update` untuk satu pemeriksaan. Root default adalah
`~/.maxsave-archive`. Alat memeriksa progress, kandidat, receipt dan autentikasi
lokal lalu mengganti satu baris dalam transaksi SQLite. Rekaman korup, volume
hilang, penurunan tinggi checkpoint, cabang lain dan riwayat terlalu jauh
menyebabkan proses berhenti. Simpan bukti dan periksa kedua salinan sebelum
melanjutkan. Jangan menginisialisasi ulang otomatis. Reorganisasi sah juga
bisa memerlukan peninjauan. Perbandingan memerlukan checkpoint lama dalam
jendela konteks kandidat baru. Lompatan lebih dari 2.112 blok melampaui batas ini.

Perlindungan terbatas pada checkpoint yang sudah tersimpan. Perubahan di
antara batas 60 blok, rollback serentak kedua volume, atau kompromi kunci lokal
tidak dapat dideteksi dengan mekanisme ini. Alat tidak menghentikan follower
atau miner lain. Tetap simpan backup privat kunci dan database asli terpisah.

### Salinan untuk node sukarela

Gunakan direktori ekspor khusus yang kosong pada awalnya dan terpisah dari
root sumber dan direktori guard. Jangan pernah menerbitkan file guard.
Ekspor bisa memakai checkpoint privat terakhir meski database sumber mundur.
Kunci lokal dan aturan asli harus tetap tersedia. Tanda mismatch memblokir ekspor.

```sh
.venv/bin/python scripts/archive_guard.py export --guard "$GUARD" \
  --native ./maxsave-rx-light --public "$HOME/msv-replica"
```

Secara default hanya `ledger-latest.bin` yang diterbitkan. Jika arsip telah
melewati segmen lengkap, tambahkan `--segments 1` hingga `--segments 16`.
Batas segmen adalah 10.000 blok. Sumber harus menyimpan objek yang diperlukan
dan, jika menyambungkan riwayat di luar jendela, frame staging yang lengkap.
Alat berjalan mundur dari checkpoint yang terautentikasi, memeriksa parent,
payload dan tip, lalu membangun ulang objek publik. Segmen lama tetap disimpan.
Publikasi atomik berlaku per objek. Bila proses terputus, ulangi ekspor.

Hanya isi direktori ekspor yang boleh disalin ke node lain. Node penerima dapat
melayaninya melalui `--rolling-dir` yang ada. Node penerima tetap perlu bukti
audit lokal sendiri untuk memulihkan snapshot dan wajib memverifikasi blok
arsip. Tidak ada unggahan atau registrasi node otomatis.

### Uji mandiri

```sh
python3 -B -m unittest discover -s tests -p test_archive_guard.py
.venv/bin/python scripts/verify_archive_guard.py --native ./maxsave-rx-light
```

Pengujian pertama memakai data sementara dan penghentian paksa proses anak
di sekitar commit. Uji segmen menggunakan batas kecil dan memerlukan zstandard.
Perintah kedua memverifikasi 120 blok historis dengan RandomX, mengekspor
checkpoint 60 dan 120, lalu membandingkan tip pemulihan pada masing-masing
batas. Kedua perintah tidak memerlukan data iMac atau akses internet.

### Pemeriksaan wajib CI untuk pemulihan arsip

Setelah suite standar, CI Linux Python 3.12 menjalankan empat tes wajib
untuk replikasi segmen, pergantian sumber, retensi dan kelanjutan unduhan.
Dari direktori utama repositori dengan virtual environment aktif, jalankan

```sh
python -m pip install --only-binary=:all: -r requirements-rolling.txt
python -B -m scripts.check_archive_tests
```

Tahap ini gagal jika tes wajib hilang, dilewati, atau ditandai sebagai
kegagalan yang diharapkan. Perbarui daftar REQUIRED bila nama tes berubah.
Uji ini memakai data sementara. Verifikasi RandomX dan pemulihan pada
volume fisik terpisah tetap perlu dilakukan secara mandiri.

### Sampel pertumbuhan lokal (#70)

Dengan engine resmi terverifikasi, jalankan dari akar repositori.

```sh
python -B scripts/verify_archive_guard.py --native ./maxsave-rx-light --measure
```

Sesudah tip dan state cocok di tinggi 60 dan 120, setiap baris JSON
melaporkan ukuran logis berkas di direktori kerja lokal, guard dan replika
sementara, termasuk berkas pendamping SQLite. `restore_s` mengukur panggilan
fetch snapshot lewat loopback. Angka ini tidak mencakup startup miner atau
replay seluruh riwayat. Dua sampel pendek belum mengukur puncak penggunaan
disk, retensi jangka panjang, atau konsumsi pada batas segmen 10.000 blok.

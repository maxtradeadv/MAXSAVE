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

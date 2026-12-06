# Mining perdana MAXSAVE di testnet lokal

Gunakan Git dan Python 3.8 atau lebih baru. Panduan ini memakai checkout
default repositori MAXSAVE. Untuk mencoba profil Discovery, ikuti
[panduan Discovery](DISCOVERY_TESTNET.md).

## Persiapan komputer baru

Buka Terminal (Finder → Applications → Utilities) di macOS atau PowerShell
(Start → PowerShell) di Windows. Siapkan Git, Python, pip dan venv.
Python 3.8 adalah minimum prototipe, bukan rekomendasi keamanan; pilih
versi yang masih didukung dan kompatibel dengan OS (3.13 telah diuji).

- macOS: jika Git belum ada, jalankan `xcode-select --install` dan selesaikan instalasi.
  Unduh [Python untuk macOS](https://www.python.org/downloads/macos/);
  periksa syarat macOS pada halaman rilis untuk komputer lama.
- Windows: instal [Git](https://git-scm.com/download/win) dan
  [Python](https://www.python.org/downloads/windows/). Aktifkan Git di
  command line, Python Launcher (py), dan Add Python to PATH jika tersedia.
- Ubuntu/Debian: jalankan `sudo apt update` lalu
  `sudo apt install git python3 python3-pip python3-venv`.

Buka ulang Terminal/PowerShell. Jalankan satu per satu:

```bash
git --version
python3 --version
python3 -m pip --version
python3 -m venv --help
```

Di Windows ganti `python3` dengan `py -3`. Berhenti jika ada error.
Tidak perlu GPU khusus, ASIC, Node.js atau Xcode lengkap.

## Instal miner dan wallet

```bash
git clone https://github.com/maxtradeadv/MAXSAVE.git
cd MAXSAVE
python3 -m venv .venv
.venv/bin/python -m pip install --upgrade pip
.venv/bin/python -m pip install --only-binary=:all: -r requirements-local.txt
.venv/bin/python -m maxsave.wallet_ui
```

Jika clone dan pembuatan `.venv` sudah berhasil, lanjutkan dari
pembaruan pip. Pada Python 3.8, pip memilih versi terbaru yang kompatibel.
Pip lama seperti 19.2.3 mungkin tidak mengenali wheel universal2 di Mac.

Di PowerShell, buat virtual environment dengan `py -3 -m venv .venv`
dan ganti `.venv/bin/python` dengan `.\.venv\Scripts\python.exe`.
Buka alamat yang dicetak oleh wallet di browser. Buat wallet jika diminta,
lalu klik **Salin alamat**. Pada tab Terminal lain, ganti
`ALAMAT_WALLET` dengan alamat itu dan jalankan dari folder MAXSAVE.

```bash
.venv/bin/python -m maxsave.local mine-cpu ALAMAT_WALLET
```

Kamu juga bisa klik **Salin perintah miner** untuk menyalin perintah yang
sudah dilengkapi alamat publik dan profil jaringan. Alternatif membuat
wallet lewat Terminal adalah `maxsave.local wallet-create`.

Miner mencari blok terus menerus dan menampilkan hash, tinggi, dan saldo
sesudah setiap blok disimpan. Tekan Ctrl+C untuk berhenti. Wallet yang
terbuka pada profil dan direktori yang sama menampilkan perubahan saldo
secara otomatis. Saat wallet mengirim, miner memberi giliran tulis dan
melanjutkan dari blok terbaru sesudah transfer tersimpan.
Untuk profil terpisah, tempatkan `--network testnet` sebelum `mine-cpu`.
Miner memakai SHA-256d dan tier Dust sebagai fixture testnet lokal.
Semua reward hanya untuk pengujian.

`wallet-open` membuka wallet dan mencetak ulang alamat publiknya.
`send ALAMAT_PENERIMA JUMLAH_ATOM` meminta kata sandi dan langsung
mencatat transfer dalam blok baru. Di aplikasi, klik **Tandatangani dan
kirim**. Saldo reward pengirim berkurang sebesar nominal transfer.
Wallet lokal menahan reward yang belum siap beserta reward baru dari
blok transfer di bagian **Reward mining menunggu konfirmasi**. Saat
pengguna menjalankan miner, wallet melepas penundaan
dan menghitung saldo dengan aturan kematangan rantai biasa. Ini kebijakan
wallet lokal dan tidak mengubah validasi blok. Cek hasil transfer dengan
`balance ALAMAT_PENERIMA` pada rantai yang sama. Jika ada antrean dari
versi sebelumnya, selesaikan dengan menambang atau batalkan lewat wallet.

CLI menyimpan metadata alamat publik terpisah agar mining tidak perlu
membuka kunci privat. Satu transaksi dapat memakai hingga 128 bagian saldo. Saat nominal
memerlukan lebih banyak bagian, wallet menggabungkan saldo yang sudah
bisa dikirim ke alamat pengirim secara otomatis, lalu mencatat satu
transfer ke penerima. Penggabungan dan transfer disimpan sekaligus.
Kembalian dikirim ke alamat pengirim.
Perbarui kedua Mac sebelum menyinkronkan blok berisi transfer multi-input. Gunakan satu proses per direktori data.
Simpan cadangan `wallet.pem` terenkripsi beserta kata sandi secara
terpisah dari database blok. Pemulihan wallet memerlukan berkas kunci dan kata sandi. Default direktori data adalah
`~/.maxsave-local`. Untuk memisahkan percobaan, tambahkan
`--data-dir DIREKTORI` sebelum subperintah.

## Aplikasi wallet lokal

Jalankan `.venv/bin/python -m maxsave.wallet_ui`, lalu buka alamat yang
dicetak oleh terminal, biasanya `http://127.0.0.1:8765/`. Di PowerShell,
gunakan `.\.venv\Scripts\python.exe -m maxsave.wallet_ui`.

Saldo dan nominal transfer di aplikasi memakai MSV uji hingga delapan
angka desimal. Masukkan jumlah tanpa pemisah ribuan, misalnya
`0,00000001`. CLI tetap menerima atom untuk transfer.

Antarmuka menyediakan pembuatan wallet terenkripsi, pemulihan alamat
wallet lama, saldo, mining hingga 10 blok per operasi, dan transfer.
Masukkan kata sandi hanya pada aplikasi lokal yang baru kamu jalankan.
Alamat, kunci terenkripsi, dan riwayat blok sama dengan CLI. Hentikan
aplikasi dengan Ctrl-C sebelum menggunakan CLI pada direktori data yang
sama. Server hanya menerima koneksi loopback. Panduan publik tidak
menghubungi server wallet dan tidak menampung kata sandi atau kunci.

## Kata sandi dan identitas wallet

Alamat publik berasal dari kunci Ed25519. Kata sandi mengenkripsi kunci
di `wallet.pem`. Alamat publik dan sidik jari berkas terenkripsi ada di
`wallet-public.json`, tanpa kata sandi. Blockchain mencatat alamat dan
transaksi, tanpa menyimpan kata sandi wallet.

Wallet baru memakai Argon2id (64 MiB, tiga iterasi, empat lane) dan
AES-256-GCM. Setelah memperbarui MAXSAVE, Anda tetap bisa membuka file
PEM lama. Gunakan **Ganti kata sandi** untuk menyimpan ulang wallet lama
dalam format Argon2id. Membuka wallet saja membiarkan file aslinya utuh.
Berkas hasil migrasi tetap bernama `wallet.pem`. Gunakan MAXSAVE yang
mendukung Argon2id untuk membuka atau memulihkan cadangan format ini.

Gunakan menu **Ganti kata sandi** atau jalankan:

```bash
.venv/bin/python -m maxsave.local wallet-password
```

Wallet meminta kata sandi lama, kata sandi baru, dan konfirmasi. Kunci,
alamat, dan saldo tetap sama. Catat label dan alamat publik lengkap
dalam manajer kata sandi, misalnya “MAXSAVE testnet — Laptop”.
Simpan cadangan `wallet.pem` terenkripsi secara terpisah, dengan label
dan tanggal. Buat cadangan baru setelah mengganti kata sandi.
Cadangan lama masih bisa dibuka dengan kata sandi lama, sehingga
perubahan kata sandi tidak mencabut akses lewat salinan lama.

Untuk uji pemulihan, salin cadangan menjadi `wallet.pem` di direktori
data baru, lalu jalankan `wallet-open` dengan `--data-dir` yang menunjuk
ke direktori itu. Cocokkan alamat yang tercetak dengan catatan.
Riwayat blok perlu dipulihkan atau disinkronkan tersendiri agar saldo
terlihat. Tidak ada reset kata sandi atau seed recovery dalam prototipe.

## Trial transfer otomatis lewat Wi-Fi privat

Perbarui kedua komputer. Pada Wi-Fi privat yang sama, catat alamat IPv4
MacBook. Hentikan wallet lama, lalu jalankan dari folder MAXSAVE.

Di MacBook:

```bash
.venv/bin/python -m maxsave.wallet_ui --lan-receive IP_MACBOOK
```

Di iMac:

```bash
.venv/bin/python -m maxsave.wallet_ui --lan-peer IP_MACBOOK
```

Ganti `IP_MACBOOK` dengan IPv4 sebenarnya di kedua perintah. Buka alamat
loopback yang dicetak masing-masing terminal. Siapkan wallet MacBook,
salin alamat publiknya, lalu kirim MSV uji dari iMac. iMac mencoba
sinkronisasi sekitar setiap tiga detik. Browser MacBook memperbarui
saldo sekitar setiap dua detik. Saat MacBook kembali online, wallet
iMac yang masih berjalan mengirim blok yang belum dikenal.

Mode penerima hanya membaca saldo dan menerima blok. Mining dan transfer
keluar dilakukan dari pengirim pada trial ini. Port TCP blok default
adalah 18765. Gunakan `--lan-port` pada kedua sisi jika ingin mengganti
port. Antarmuka dan kata sandi wallet tetap di loopback, sementara
pertukaran blok berjalan pada IP privat yang ditentukan. Mode LAN
belum memiliki autentikasi peer dan hanya untuk jaringan tepercaya.
Secara default, trial ini memakai profil lokal yang sudah ada.

### Menjalankan profil testnet terpisah

Tambahkan `--network testnet` pada kedua perintah wallet untuk memulai
rantai uji baru. Alamat lokal aplikasi tetap tercetak di terminal.
Mode ini memakai direktori `~/.maxsave-testnet` dan genesis terpisah.
Wallet akan meminta pembuatan wallet baru jika direktori itu kosong.
Riwayat dan saldo dari `~/.maxsave-local` tetap tersedia saat menjalankan
wallet tanpa opsi tersebut.

Penanda P2P, berkas checkpoint, dan tanda tangan transaksi mengikat
identitas genesis. SQLite memeriksa identitasnya sebelum membuka rantai.
Perintah CLI dan node mandiri juga menerima `--network testnet`.
Profil ini menggunakan difficulty tetap untuk uji serta transport
loopback atau IPv4 privat. Pengujian internet belum dilakukan.

## Trial lintas jaringan melalui VPN privat

Siapkan VPN privat yang didukung oleh masing-masing perangkat. Hubungkan
kedua perangkat ke jaringan VPN yang sama, tetapi gunakan sambungan
internet berbeda. Contohnya Wi-Fi rumah untuk iMac dan hotspot untuk
MacBook. Ambil IPv4 masing-masing dari aplikasi VPN. Mode ini mendukung
alamat privat biasa dan rentang `100.64.0.0/10` yang umum dipakai oleh
VPN mesh. Pemilihan alamat hanya menentukan cara MAXSAVE membuka soket.
Enkripsi dan autentikasi perangkat bergantung pada VPN yang sudah disetel.

MacBook menerima blok hanya dari alamat iMac yang disebutkan:

```bash
.venv/bin/python -m maxsave.wallet_ui --network testnet --vpn --lan-receive IP_VPN_MACBOOK --allow-peer IP_VPN_IMAC
```

iMac mengirim otomatis:

```bash
.venv/bin/python -m maxsave.wallet_ui --network testnet --vpn --lan-peer IP_VPN_MACBOOK
```

Buka wallet pada alamat loopback yang dicetak. Pastikan VPN mengizinkan
iMac mencapai port TCP 18765 pada MacBook. Kedua aplikasi memakai
profil testnet terpisah. Jika direktori testnet kosong, buat wallet
uji baru dan tambang beberapa blok sebelum mengirim.

1. Kirim 0,01 MSV uji dari iMac ke alamat wallet testnet MacBook.
   Tunggu sampai transfer muncul di **Riwayat transfer masuk** dan catat saldo.
2. Matikan koneksi internet MacBook. Biarkan wallet iMac berjalan.
   Kirim 0,02 MSV uji ke alamat yang sama. Tunggu sampai wallet iMac
   menampilkan **Sinkronisasi tertunda**. Segarkan halaman wallet MacBook
   dan pastikan transfer 0,02 MSV belum muncul.
3. Sambungkan MacBook kembali ke hotspot dan VPN. Jika alamat VPN
   berubah, perbarui alamat tujuan di pengirim. Dengan alamat tetap,
   biarkan kedua aplikasi berjalan. Tunggu hingga wallet iMac
   menampilkan **Peer sudah mengenal blok hingga tinggi** dengan tinggi
   yang mencakup transfer terbaru. Cocokkan hash untuk memastikan blok
   itu juga berada di rantai aktif MacBook.
   Segarkan wallet MacBook, lalu periksa bahwa transfer 0,02 MSV
   muncul sekali dan saldo naik 0,02 MSV. Salin hash bloknya dan bandingkan
   hasil `chain-proof` pada kedua perangkat seperti di bawah.
4. Ulangi dengan menghentikan wallet penerima memakai **Ctrl+C**
   sebelum mengirim satu transfer lagi. Buka kembali wallet MacBook
   dengan perintah penerima yang sama dan ulangi pemeriksaan.
   Ini juga menguji pemulihan rantai tersimpan saat wallet dimulai ulang.

Antarmuka wallet dan kata sandinya tetap di loopback.

Untuk setiap transfer MSV uji yang sudah diterima, buka **Riwayat transfer
masuk** di MacBook. Pilih baris dengan nominal dan tinggi blok yang sesuai,
lalu klik **Salin hash blok**. Daftar menampilkan hingga sepuluh output dari
transaksi pada rantai aktif, termasuk kembalian. Profil di bagian atas
wallet menunjukkan rantai yang sedang dibaca. Tempel hash yang sama
pada perintah ini di kedua komputer:

```bash
.venv/bin/python -m maxsave.local --network testnet chain-proof HASH_BLOK
```

Perintah menampilkan hash, tinggi, dan output transaksi pada blok yang
sudah divalidasi. Bandingkan bidang `genesis`, `block`, dan `outputs`.
Jumlah konfirmasi dapat berbeda jika salah satu tip lebih maju. Jika
transfer memakai profil LAN lama, hilangkan `--network testnet`.
Untuk memverifikasi satu output secara khusus, alamat penerima dan
jumlah atom dapat ditambahkan setelah hash. Kondisi kedua sambungan
internet perlu dicatat terpisah dari bukti on-chain.

Uji cloud mencakup pemilihan alamat, pembatasan IP sumber, transfer,
dan sambung ulang pada proses terpisah. Rute VPN lintas dua sambungan
internet dan kompatibilitas klien VPN pada Catalina belum diuji.

## Trial transfer antara iMac dan MacBook

Buat wallet sendiri di MacBook. Catat label “Wallet MacBook” bersama
alamat publiknya agar mudah mengenalinya. Gunakan alamat tersebut
sebagai penerima transfer di iMac. Untuk percobaan awal, cukup iMac
yang menambang. Keluar dari aplikasi wallet pada kedua komputer
sebelum memakai direktori datanya lewat CLI.

Dari folder repo di iMac, ekspor rantai aktif setelah transfer berhasil.

```bash
.venv/bin/python -m maxsave.local chain-export ~/Desktop/maxsave-trial.msv
```

Kirim berkas ke MacBook lewat AirDrop atau USB, lalu simpan di Downloads.
Berkas ini berisi blok dan transaksi uji. Kunci dan kata sandi wallet
tetap di komputer masing-masing.

```bash
.venv/bin/python -m maxsave.local chain-import ~/Downloads/maxsave-trial.msv
.venv/bin/python -m maxsave.wallet_ui
```

Impor memvalidasi blok dan menambahkan blok baru secara atomik. Rantai
dengan kerja paling besar tetap dipilih, dan tip lama dipertahankan saat
kerjanya sama. Output `imported_tip_active` menunjukkan apakah tip
yang dibawa berkas menjadi tip aktif. Gunakan nama berkas baru saat
mengekspor lagi. Perintah ekspor menolak menimpa berkas yang sudah ada.

## PWA panduan

Folder `pwa/` memuat seluruh berkas situs statis. Jalankan server
untuk memeriksa panduan pada komputer sendiri:

```bash
python3 -m http.server 8000 --bind 127.0.0.1 --directory pwa
```

Buka `http://localhost:8000/`. Service worker menyimpan panduan
offline setelah kunjungan awal. Paket Python dan checkout GitHub
tetap perlu diunduh untuk instalasi pertama. Jika browser mendukungnya,
gunakan tombol **Pasang panduan** atau menu instalasi browser.

Untuk hosting, sajikan isi folder lewat HTTPS, baik dari root maupun
subfolder. Manifest dan service worker memakai URL relatif. Panduan
menyiapkan perintah untuk terminal, dan tidak membutuhkan input wallet di browser. Lokasi produksi panduan menyusul keputusan pemilik.

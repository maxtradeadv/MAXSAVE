# Mining perdana MAXSAVE di testnet lokal

Jalankan dari checkout branch `fix/direct-wallet-transfer` atau branch
yang sudah memuatnya. Gunakan Git dan Python 3.8 atau lebih baru.

```bash
git clone --branch fix/direct-wallet-transfer https://github.com/maxtradeadv/MAXSAVE.git
cd MAXSAVE
python3 -m venv .venv
.venv/bin/python -m pip install --upgrade pip
.venv/bin/python -m pip install --only-binary=:all: -r requirements-local.txt
.venv/bin/python -m maxsave.local wallet-create
```

Jika clone dan pembuatan `.venv` sudah berhasil, lanjutkan dari
pembaruan pip. Pada Python 3.8, pip memilih versi terbaru yang kompatibel.
Pip lama seperti 19.2.3 mungkin tidak mengenali wheel universal2 di Mac.

Di PowerShell, buat virtual environment dengan `py -3 -m venv .venv`
dan ganti `.venv/bin/python` dengan `.\.venv\Scripts\python.exe`.
Masukkan kata sandi di terminal. Setelah membuat wallet, miner dan saldo
menggunakan alamat publik yang sama secara otomatis. Wallet yang dibuat
dengan versi lama perlu dibuka sekali dengan `wallet-open`.

```bash
.venv/bin/python -m maxsave.local mine
.venv/bin/python -m maxsave.local mine --blocks 3
.venv/bin/python -m maxsave.local balance
```

Perintah pertama menambang satu blok. Blok kedua menjadi sumber reward
untuk blok pertama. Setelah tiga blok tambahan, saldo yang bisa
dibelanjakan pada blok berikutnya akan tercantum sebagai
`spendable_next_block_atoms`. Miner memakai SHA-256d dan tier Dust
sebagai fixture testnet lokal. Semua reward hanya untuk pengujian.

`wallet-open` membuka wallet dan mencetak ulang alamat publiknya.
`send ALAMAT_PENERIMA JUMLAH_ATOM` meminta kata sandi dan langsung
mencatat transfer dalam blok baru. Di aplikasi, klik **Tandatangani dan
kirim**. Saldo reward pengirim berkurang sebesar nominal transfer.
Wallet lokal menahan reward yang belum siap beserta reward baru dari
blok transfer di bagian **Reward mining menunggu konfirmasi**. Saat
pengguna menjalankan `mine` atau klik **Tambang**, wallet melepas penundaan
dan menghitung saldo dengan aturan kematangan rantai biasa. Ini kebijakan
wallet lokal dan tidak mengubah validasi blok. Cek hasil transfer dengan
`balance ALAMAT_PENERIMA` pada rantai yang sama. Jika ada antrean dari
versi sebelumnya, selesaikan dengan menambang atau batalkan lewat wallet.

CLI menyimpan metadata alamat publik terpisah agar mining tidak perlu
membuka kunci privat. Wallet dapat menggabungkan hingga 128 bagian saldo
yang sudah bisa dibelanjakan. Kembalian dikirim ke alamat pengirim.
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

## Trial transfer lewat Wi-Fi privat

Pada branch LAN, kedua Mac dapat bertukar blok uji tanpa berkas.
Buat wallet penerima di MacBook, salin alamatnya, lalu kirim saldo uji
ke alamat itu di aplikasi iMac dengan **Tandatangani dan kirim**.
Untuk trial awal cukup iMac yang
menambang. Tutup aplikasi wallet pada kedua komputer sesudah transfer.
Jalankan perintah di bawah dari folder MAXSAVE masing-masing.

Di MacBook, ganti `IP_MACBOOK` dengan alamat IPv4 di pengaturan Wi-Fi,
lalu jalankan node. Biarkan berjalan sampai menerima blok.

```bash
.venv/bin/python -m maxsave.node --store ~/.maxsave-local/blocks.sqlite3 --bind IP_MACBOOK --port 18765
```

Dari iMac, kirim cabang aktif ke alamat yang sama.

```bash
.venv/bin/python -m maxsave.local chain-push IP_MACBOOK 18765
```

MacBook memvalidasi dan menyimpan setiap blok sebelum mengakui penerimaan.
Setelah pengiriman, hentikan node MacBook dengan Ctrl-C, lalu buka wallet
untuk melihat saldo. Alamat LAN hanya digunakan untuk transport blok
uji pada jaringan tepercaya. Antarmuka wallet tetap di 127.0.0.1.
Sinkronisasi dipicu manual dan belum memakai autentikasi antar-peer.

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

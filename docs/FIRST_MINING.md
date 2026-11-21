# Mining perdana MAXSAVE di testnet lokal

Jalankan dari checkout branch `prototype/local-wallet-ui` atau branch
yang sudah memuatnya. Gunakan Git dan Python 3.8 atau lebih baru.

```bash
git clone --branch prototype/local-wallet-ui https://github.com/maxtradeadv/MAXSAVE.git
cd MAXSAVE
python3 -m venv .venv
.venv/bin/python -m pip install --only-binary=:all: -r requirements-local.txt
.venv/bin/python -m maxsave.local wallet-create
```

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
`send ALAMAT_PENERIMA JUMLAH_ATOM` meminta kata sandi, lalu menandatangani
dan memasukkan transfer ke blok lokal berikutnya. Cek hasil dengan
`balance ALAMAT_PENERIMA` pada direktori data rantai yang sama.
CLI menyimpan metadata alamat publik terpisah agar mining tidak perlu
membuka kunci privat. Transaksi mendukung
satu input dan kembalian. Gunakan satu proses per direktori data.
Simpan cadangan `wallet.pem` terenkripsi beserta kata sandi secara
terpisah dari database blok. Pemulihan wallet memerlukan berkas kunci dan kata sandi. Default direktori data adalah
`~/.maxsave-local`. Untuk memisahkan percobaan, tambahkan
`--data-dir DIREKTORI` sebelum subperintah.

## Aplikasi wallet lokal

Jalankan `.venv/bin/python -m maxsave.wallet_ui`, lalu buka alamat yang
dicetak oleh terminal, biasanya `http://127.0.0.1:8765/`. Di PowerShell,
gunakan `.\.venv\Scripts\python.exe -m maxsave.wallet_ui`.

Antarmuka menyediakan pembuatan wallet terenkripsi, pemulihan alamat
wallet lama, saldo, mining hingga 10 blok per operasi, dan transfer.
Masukkan kata sandi hanya pada aplikasi lokal yang baru kamu jalankan.
Alamat, kunci terenkripsi, dan riwayat blok sama dengan CLI. Hentikan
aplikasi dengan Ctrl-C sebelum menggunakan CLI pada direktori data yang
sama. Server hanya menerima koneksi loopback. Panduan publik tidak
menghubungi server wallet dan tidak menampung kata sandi atau kunci.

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

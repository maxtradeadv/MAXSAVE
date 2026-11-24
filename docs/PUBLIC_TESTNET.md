# MAXSAVE Public Testnet

Profil `public-testnet` memakai satu bootstrap HTTPS. Miner mengambil
ujung rantai dari bootstrap dan mengirim kandidat blok ke sana. Bootstrap
menerima blok yang memperpanjang ujung aktif, jadi peserta mengikuti
urutan yang diterima hub. Percobaan ini mengandalkan bootstrap untuk memilih
rantai dan menyediakan layanan. Belum ada failover ke operator lain.
Setelah endpoint lolos uji HTTPS dari luar server, bagikan URL tersebut
untuk percobaan peserta.

Genesis mulai dengan saldo nol dan alokasi cadangan nol. Setiap blok yang
diterima memberi 1 MSV uji atau 100.000.000 atom kepada miner blok itu.
Reward matang dua tinggi blok setelah dikreditkan. Target SHA-256d tetap
memberi rata-rata sekitar 65.536 percobaan per blok. Waktu penemuan blok
bervariasi menurut perangkat dan hasil pencarian nonce. Batas percobaan
ini adalah tinggi blok 2.048. Kolom tier harus bernilai nol dan transfer
dinonaktifkan.

## Jalankan bootstrap di Cloudflare Workers Free

Konfigurasi [bootstrap](../wrangler.bootstrap.jsonc) membuat Worker `bootstrap`
terpisah untuk akun yang mengelola `maxsave.workers.dev`. Satu Durable Object
menyimpan rantai aktif di SQLite. Miner yang berjalan di komputer peserta
mengirim blok untuk divalidasi oleh Worker. Sebarkan perintah miner setelah
endpoint HTTPS melewati pemeriksaan di bawah.

Siapkan Node.js 22.12 atau lebih baru dan dependensi Python dari
`requirements-local.txt`. Dari root checkout, jalankan simulasi deploy dan uji
dengan miner Python. Pengujian memulai Worker lokal dan memakai data sementara.

```bash
npx --yes wrangler@4.166.0 deploy --config wrangler.bootstrap.jsonc --dry-run
python -B scripts/check-cloudflare-bootstrap.py
```

Gunakan akun `maxsave` dengan paket Workers Free. Login Wrangler membuka
otorisasi di browser. Sesudah login, periksa akun aktif dan jalankan deploy
dengan konfigurasi bootstrap agar migrasi SQLite pertama diterapkan.

```bash
npx --yes wrangler@4.166.0 login
npx --yes wrangler@4.166.0 whoami
npx --yes wrangler@4.166.0 deploy --config wrangler.bootstrap.jsonc
curl --fail --silent --show-error https://bootstrap.maxsave.workers.dev/v1/status
```

Di PowerShell, gunakan `curl.exe` untuk pemeriksaan status. Pada penyimpanan
baru, status harus menunjukkan tinggi nol, tip sama dengan genesis dan
`max_height` bernilai 2.048. Lanjutkan ke langkah mining di bawah dengan URL
`https://bootstrap.maxsave.workers.dev` dan folder data public testnet baru.
Setelah mining, cocokkan tinggi dan hash tip dengan respons `/v1/status`.

Workers Free memiliki kuota harian untuk permintaan dan operasi SQLite. Miner
mengambil blok lewat permintaan API, jadi pantau pemakaian saat jumlah peserta
bertambah. [Kuota Durable Objects](https://developers.cloudflare.com/durable-objects/platform/pricing/)

## Jalankan bootstrap di Linux

Gunakan checkout yang memuat modul `maxsave.bootstrap` dan
`maxsave.public_miner`. Contoh ini memakai checkout di `/opt/maxsave`
dan akun layanan `maxsave-testnet`. Siapkan dependensi dari root checkout
Public Testnet.

```bash
python3 -m venv .venv
.venv/bin/python -m pip install --upgrade pip
.venv/bin/python -m pip install --only-binary=:all: -r requirements-local.txt
```

Simpan unit berikut di `/etc/systemd/system/maxsave-bootstrap.service`.
Gunakan akun layanan yang sudah ada dan beri akses baca serta eksekusi ke
checkout dan virtual environment.

```ini
[Unit]
Description=MAXSAVE Public Testnet bootstrap
After=network.target

[Service]
User=maxsave-testnet
WorkingDirectory=/opt/maxsave
StateDirectory=maxsave-bootstrap
StateDirectoryMode=0700
ExecStart=/opt/maxsave/.venv/bin/python -B -m maxsave.bootstrap --data-dir /var/lib/maxsave-bootstrap --bind 127.0.0.1 --port 18766
Restart=on-failure

[Install]
WantedBy=multi-user.target
```

Simpan direktori `/var/lib/maxsave-bootstrap` pada disk persisten.
Bootstrap menyimpan rantai di `/var/lib/maxsave-bootstrap/blocks.sqlite3`
dan memuatnya kembali saat dimulai. Gunakan satu proses bootstrap untuk
direktori ini.

```bash
sudo systemctl daemon-reload
sudo systemctl enable --now maxsave-bootstrap
curl --fail --silent --show-error http://127.0.0.1:18766/v1/status
```

### Sambungkan reverse proxy HTTPS

Gunakan nama DNS yang Anda kelola. `bootstrap.example.org` adalah
placeholder yang harus diganti. Tambahkan konfigurasi berikut pada
Caddy yang sudah melayani HTTPS.

```caddyfile
bootstrap.example.org {
    handle /v1/* {
        header Cache-Control "no-store"
        reverse_proxy 127.0.0.1:18766
    }
    handle {
        respond 404
    }
}
```

Atur batas waktu baca dan batas ukuran untuk header serta body pada ingress
HTTPS. Batas body perlu memuat satu blok biner. Gunakan `Cache-Control: no-store`
dan pastikan proxy atau CDN meneruskannya agar status dan blok terbaru dibaca
langsung. Validasi konfigurasi proxy, muat ulang, lalu uji HTTPS dari perangkat
di luar host bootstrap. Port `18766` tetap mendengarkan di loopback.

```bash
BOOTSTRAP_URL=https://bootstrap.example.org
curl --fail --silent --show-error "$BOOTSTRAP_URL/v1/status"
```

Respons JSON memuat `protocol` bernilai `maxsave-bootstrap-v1`,
`genesis`, `height`, `tip`, dan `max_height` bernilai `2048`.
Pada data baru, `height` bernilai `0` dan `tip` sama dengan
`genesis`. Bagikan URL HTTPS, commit yang dipakai, dan hash genesis
kepada peserta setelah pemeriksaan berhasil.

## Buat wallet dan tambang blok pertama

Jalankan perintah dari root checkout pada komputer miner. Gunakan URL
bootstrap peserta dan folder data khusus untuk profil ini.

```bash
BOOTSTRAP_URL=https://bootstrap.example.org
TESTNET_DATA="$HOME/.maxsave-public-testnet"
.venv/bin/python -m maxsave.local --network public-testnet --data-dir "$TESTNET_DATA" wallet-create
```

Buat kata sandi saat diminta. Salin alamat publik yang dicetak, lalu
ganti `ALAMAT_WALLET` pada contoh berikut. Untuk wallet yang sudah ada,
gunakan `wallet-open` dengan profil dan direktori yang sama.

```bash
.venv/bin/python -m maxsave.public_miner --bootstrap "$BOOTSTRAP_URL" --data-dir "$TESTNET_DATA" --blocks 3 ALAMAT_WALLET
.venv/bin/python -m maxsave.local --network public-testnet --data-dir "$TESTNET_DATA" balance ALAMAT_WALLET
```

Untuk Windows, jalankan langkah yang sama dari PowerShell. Siapkan
`.venv` pada checkout Public Testnet jika belum tersedia.

```powershell
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install --only-binary=:all: -r requirements-local.txt
```

```powershell
$BootstrapUrl = 'https://bootstrap.example.org'
$TestnetData = Join-Path $HOME '.maxsave-public-testnet'
.\.venv\Scripts\python.exe -m maxsave.local --network public-testnet --data-dir $TestnetData wallet-create
.\.venv\Scripts\python.exe -m maxsave.public_miner --bootstrap $BootstrapUrl --data-dir $TestnetData --blocks 3 ALAMAT_WALLET
.\.venv\Scripts\python.exe -m maxsave.local --network public-testnet --data-dir $TestnetData balance ALAMAT_WALLET
```

Keluaran `balance` memuat `mature_next_block_atoms` dan `immature_atoms`.
Tanpa `--blocks`, gunakan Ctrl+C untuk berhenti. Kunci wallet dan kata sandi
tetap berada di komputer peserta.

## Verifikasi rantai dan restart

1. Ambil status HTTPS sebelum dan sesudah mining. Periksa bahwa genesis
   dan batas tinggi tetap sama, tinggi bertambah, dan tip berubah.
2. Jalankan miner dari folder data lain atau komputer kedua. Miner
   mengambil blok yang belum dimiliki dan memvalidasinya dari genesis
   yang sama. Cocokkan hasilnya dengan status bootstrap.
3. Saat tidak ada pengiriman blok, catat status, jalankan
   `sudo systemctl restart maxsave-bootstrap`, lalu cek status lagi.
   Genesis, tinggi, dan tip harus sama. Tambang lagi untuk memeriksa
   bahwa bootstrap dapat menerima kelanjutan rantai yang tersimpan.
4. Saat tinggi mencapai 2.048, catat tip terakhir dan hentikan miner.
   Simpan database dan catatan pengujian sebelum menyiapkan percobaan lain.

API ini menyediakan `GET /v1/status` untuk status,
`GET /v1/blocks?after=HASH` untuk menyusul dari hash yang dikenal,
dan `POST /v1/blocks` untuk mengirim satu blok biner dengan tipe
`application/octet-stream`. Endpoint GET blok mengembalikan hingga
delapan blok per halaman, masing-masing sebagai hex dalam JSON. CLI
miner menangani pengodean dan validasi blok.

[PWA MAXSAVE](https://coin.maxsave.workers.dev/) tetap menyajikan
panduan yang sudah dipublikasikan. Perintah di atas menghubungkan miner
langsung ke bootstrap Public Testnet.

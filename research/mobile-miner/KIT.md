# MAXSAVE Mining Mobile Kit

Panduan integrasi pihak ketiga untuk menjalankan miner MAXSAVE sebagai
PWA di origin HTTPS sendiri. Kit memakai paket mandiri yang sama dengan
trial Safari dan browser CI. Pengguna memulai dan menghentikan mining
di halaman aktif. Alamat reward adalah alamat publik 64 digit hex huruf
kecil. Pengelolaan kunci dan penandatanganan transaksi tetap di wallet.

## Buat paket mandiri

Checkout commit rilis yang ingin digunakan. Isi direktori build dengan
`mobile-probe.js`, `mobile-probe.wasm`, `online-wallet-policy.mjs`,
`RandomX-LICENSE`, `SoftFloat-LICENSE`, dan `icon-180.png` dari build
Mobile yang sudah diperiksa. Workflow Mobile menghasilkan aset tersebut
dari upstream yang dipin dan menjalankan tes browser sebelum publish.
Gunakan artefak build rilis tepercaya.

Untuk rilis yang baru dipasang, [run 52298888234](https://github.com/maxtradeadv/MAXSAVE/actions/runs/52298888234)
membangun commit `1accb24`. Selama artefaknya tersedia, unduh dengan
GitHub CLI yang memiliki akses ke repo.

```sh
gh run download 52298888234 --repo maxtradeadv/MAXSAVE \
  --name maxsave-mobile-benchmark --dir ./mobile-preview
```

Artefak workflow bertahan tiga hari. Jika kedaluwarsa, pakai salinan
rilis yang sudah disimpan atau jalankan ulang langkah build Mobile untuk
commit yang diperiksa.

Jalankan dari root repo setelah menyiapkan Python di lingkungan virtual
`.venv` seperti pada langkah 1 di panduan Coin.

**macOS / Linux**

```sh
.venv/bin/python research/mobile-miner/package-mesh.py \
  --compiled ./mobile-preview --output ./mobile-kit-site \
  --gateway https://relay-a.example --operator tim_a \
  --gateway https://relay-b.example --operator tim_b \
  --session-mib 64
```

**Windows PowerShell**

```powershell
.\.venv\Scripts\python.exe research/mobile-miner/package-mesh.py --compiled ./mobile-preview --output ./mobile-kit-site --gateway https://relay-a.example --operator tim_a --gateway https://relay-b.example --operator tim_b --session-mib 64
```

Ganti kedua origin contoh dengan gateway yang sudah disiapkan operator.
Gunakan label yang sama untuk beberapa origin dengan pengelola yang
sama. Sajikan isi direktori output di root origin HTTPS khusus. Terapkan
aturan dari `_headers` pada server. Sajikan modul `.mjs` sebagai JavaScript
dan WASM sebagai `application/wasm`. Lokasi root menjadi halaman miner
dan `/monitor/` menjadi monitor.

## Kontrak gateway

| Permintaan | Fungsi |
|---|---|
| `GET /api/v2/status` | Cocokkan genesis lokal, versi emisi, dan kesiapan database. |
| `GET /api/v2/blocks?after=N` | Ambil frame jurnal setelah cursor milik gateway itu. |
| `GET /api/v2/branch?id=...` | Bandingkan cabang bila gateway mendukung locator. |
| `GET /api/v2/mempool?after=N` | Ambil kandidat transaksi untuk divalidasi lokal. |
| `OPTIONS /api/v2/blocks` | Izinkan browser pada origin PWA mengirim POST JSON. |
| `POST /api/v2/blocks` | Kirim kandidat blok yang telah diperiksa miner. |

Izinkan origin PWA melalui CORS pada GET dan POST. Untuk preflight
izinkan metode POST dan header `Content-Type`. Browser memanggil API
tanpa kredensial. Simpan token internal di reverse proxy milik operator.
Lihat [Relay Kit](../../docs/COMMUNITY_RELAYS.md) untuk menyiapkan
gateway dan [cek trial](../../docs/MOBILE_WAN_TRIAL.md) untuk memeriksa
rute serta CORS dari jaringan klien.

## Penerimaan dan pengujian

- Acknowledgement relay menunjukkan kandidat diterima untuk dilayani.
  Konfirmasi kredit atau reward mengikuti chain aktif yang sudah
  terverifikasi. Gunakan ID blok untuk menelusuri hasilnya.
- Uji dari profil browser baru. Setelah hash berjalan, putus hanya satu
  gateway staging. Catat relay yang aktif sebelum dan setelah gangguan,
  kelanjutan hash, tinggi terverifikasi, dan hasil buka ulang.
- Batas sesi 64 MiB berlaku pada payload API mining dan checkpoint.
  Trafik aset web, overhead jaringan, serta jalur monitor dihitung terpisah.
- Telemetri mati secara default. Tambahkan `--telemetry HTTPS_ORIGIN` bila
  operator menyediakan endpoint telemetri yang sesuai dan pengguna
  mengaktifkan pelaporan. `/monitor/#wallet-local` mendukung pencarian
  perangkat dari sampel publik secara lokal.
- Jalankan uji kemasan dari root repo.

```sh
python3 -B -m unittest discover -s tests -p test_mobile_mesh_package.py
node --test research/mobile-miner/gateways.test.mjs
```

## Hubungan dengan Exchange Kit

Mining Kit menangani sesi mining lokal dan pengiriman blok melalui relay.
[Exchange Kit](../exchange/SDK.md) menangani integrasi ledger exchange.
Pihak ketiga dapat menghubungkan keduanya di sisi aplikasi dengan alamat
publik serta konfirmasi chain yang diperiksa sendiri. Sandbox HTTP
exchange menggunakan aset simulasi. Pool, pembagian hasil, dan pencairan
otomatis berada di luar kontrak PWA ini.

# Exchange Kit 0.2 · API Python untuk pengujian integrasi

**Batasi ke jaringan uji dan saldo simulasi.** Modul ini dapat meneruskan transaksi bertanda tangan melalui peer yang diberikan operator. Panggilan tersebut bisa memindahkan dana jika memakai jaringan nyata. Demo dan pengujian bawaan menggunakan data sementara. Coin tidak mengelola dana atau akun nasabah. API HTTPS simulasi berjalan terpisah.

## API HTTPS publik untuk pihak ketiga

[https://exchange.maxsave.workers.dev/](https://exchange.maxsave.workers.dev/)
menyediakan simulasi kontrak HTTP tanpa instalasi engine. Server ini terpisah
dari Coin, buku SDK lokal dan jaringan MSV. Setiap respons aplikasi memuat
`mode: "sandbox"` dan `mainnet: false`. Alamat simulasi tidak valid untuk
transfer. Jangan kirim data nasabah, alamat asli, transaksi atau kunci.

Jalankan dari root repo dengan Python 3 tanpa dependensi eksternal.

```sh
python3 -B research/exchange/public/check.py
```

Contoh untuk aplikasi backend pihak ketiga dengan Python 3.

```python
from research.exchange.public.check import call

session = call("/session", 201)
token = session["token"]
print(call("/deposit", 200, token))
print(call("/balance", 200, token))
order = dict(request_id="order-01", destination=session["destination"], atoms=40)
print(call("/withdraw", 201, token, order))
print(call("/withdraw", 200, token))
print(call("/balance", 200, token))
```

- POST /session tanpa body atau autentikasi membuat saldo sintetis 70 atom
  selama 30 menit. Respons 201 berisi token, destination dan expires_at
  dalam milidetik Unix. Simpan token hanya di backend. Jangan taruh di URL.
- Kirim `Authorization: Bearer TOKEN` pada semua operasi akun. Token hilang
  atau kedaluwarsa menghasilkan 401. Batas per IP per lokasi Cloudflare
  sekitar 5 sesi dan 60 panggilan akun termasuk pembuatan sesi per menit.
  Saat menerima 429 tunggu sebelum mencoba lagi.
- GET /deposit mengembalikan satu kredit simulasi tetap. GET /balance
  mengembalikan available_atoms. Genesis, tip dan tinggi blok bernilai null.
- POST /withdraw memakai JSON dengan Content-Length maksimal 4.096 byte.
  Hanya tujuan `sandbox-recipient` yang diterima. Gunakan ID unik per sesi
  dengan format seperti API lokal. Respons 201 untuk reservasi baru, 200
  untuk pengulangan identik dan 409 untuk konflik ID atau saldo kurang.
- GET /withdraw menampilkan reservasi. Status berhenti di reserved dengan
  txid null. Tidak ada penandatanganan, siaran transaksi atau settlement.
  Saldo 70 menjadi 30 setelah satu reservasi 40. Untuk menguji settlement
  dan validasi dua jurnal gunakan prosedur lokal di bawah.
- Implementasi Worker di `research/exchange/public` memerlukan Durable
  Objects SQLite dan rate limiting. Operator yang melakukan self-host
  perlu menyesuaikan nama Worker dan URL klien. Gunakan akun yang sesuai
  dan jalankan `wrangler deploy` dari direktori tersebut setelah tes.

## API HTTP lokal untuk integrasi bursa

Gunakan akun OS privat, Python 3.12 atau 3.13, dependensi
`requirements-online.txt` dan ZIP engine resmi sesuai platform yang sudah
diverifikasi. Dari akar repo, aktifkan virtual environment dan jalankan
uji lengkap dua node dengan kunci sementara dan jaringan simulasi.

```sh
python -I -Bu research/exchange/two_nodes.py
```

Gunakan `--archive PATH_ZIP` bila ZIP tidak ada di lokasi standar.
Uji otomatis membaca alamat deposit lewat HTTP, mengirim pembayaran lewat
peer lokal, menunggu dua konfirmasi, mereservasi 40 dari 70 atom lewat HTTP,
menandatangani secara terpisah, menguji relay mati dan ACK hilang, lalu
memeriksa status `settled`, saldo 30 dan penerimaan 40 atom di kedua jurnal.
Dua node pada satu mesin belum membuktikan independensi operator.

### Coba dari dua terminal

Di terminal pertama jalankan perintah berikut untuk membuka sandbox.

```sh
python -I -Bu research/exchange/two_nodes.py --serve 18449
```

Tunggu baris `Sandbox access file`. Di terminal kedua gunakan path file
yang dicetak, termasuk nama file. Jaga kerahasiaan file ini karena memuat
token sementara. Jangan mengunggah file atau memasukkannya ke repo.

```sh
python -B research/exchange/try_http.py "PATH_ACCESS_JSON"
```

Klien memakai HTTP di `127.0.0.1:18449`. Saldo awal 70 atom menjadi 30
tersedia dengan 40 direservasi. Mode interaktif berhenti di `reserved`
untuk mencegah penandatanganan otomatis atas permintaan klien.
Ctrl+C di server menutup sandbox dan menghapus buku sementara.
Jika buku kedaluwarsa, buat sesi baru. 100.000.000 atom setara 1 MSV.

### Kontrak backend

Kirim header `Authorization: Bearer TOKEN` di setiap permintaan. Satu
listener terikat pada satu akun yang dipilih operator. Tanpa query string.
Semua respons normal berupa JSON. GET menyertakan genesis, tip dan hold.

| Metode | Path | Hasil |
|---|---|---|
| GET | /deposit | Alamat terdaftar dan daftar deposit beserta key, atoms, height dan credited |
| GET | /balance | available_atoms setelah reservasi. Periksa hold sebelum memakai saldo |
| POST | /withdraw | Reservasi lokal dengan Content-Type application/json |
| GET | /withdraw | Daftar request_id, atoms, txid dan stage |

Body POST berisi tepat tiga field. Gunakan ID unik global sepanjang 1–96
karakter ASCII alfanumerik, tanda hubung atau garis bawah. Gunakan alamat
tujuan yang valid dan jumlah atom bulat positif. Batas body 4.096 byte.

```python
from research.exchange.http_api import Client, serve

# book adalah Exchange berbasis file yang telah disinkronkan di bawah.
# Operator menyediakan token per akun dari secrets.token_hex(32).
with serve(book, "customer-01", token, port=18449) as port:
    client = Client(port, token)  # dapat berjalan di proses lain
    code, balance = client.request("/balance")
    if code == 200 and not balance["hold"]:
        code, result = client.request("/withdraw", dict(
            request_id=request_id, destination=destination, atoms=amount_atoms))
    # Pertahankan context selama layanan berjalan.
```

HTTP 201 berarti reservasi baru. HTTP 200 dengan created=false berarti
permintaan identik sudah tercatat. Periksa GET /withdraw untuk statusnya.
Setelah timeout gunakan ID dan isi yang sama. HTTP 400 menunjukkan input
salah, 401 token salah, 409 konflik ID atau saldo kurang, 503 buku belum
siap. Saat hold terisi hentikan operasi termasuk pengkreditan saldo.
Jangan menjumlah ulang seluruh daftar deposit setiap kali polling.

Operator wajib memanggil book.sync saat tip berubah dan menjalankan
persetujuan serta pengiriman sesuai bagian Penarikan. Listener membaca
buku terakhir dan tidak menyinkronkan node sendiri. Tidak ada endpoint
untuk menambah saldo, mengunggah kunci, menandatangani atau menyiarkan
transaksi. Gunakan hanya untuk uji backend privat di loopback. Jangan
teruskan port ke internet atau PWA. Belum ada autentikasi nasabah, limit
per akun, rotasi token otomatis atau audit kesiapan dana riil.

## Uji lokal

Dari akar checkout dengan dependensi requirements-online.txt aktif, jalankan

    python -m unittest discover -s research/exchange -v

Tes test_sdk.py memperlihatkan siklus lengkap dengan tanda tangan asli, data simulasi dan relay tiruan. Tes dua jurnal memakai SQLite dan pemeriksa PoW tiruan. Jangan gunakan pemeriksa tiruan di luar tes.

## Menghubungkan aplikasi bursa

Gunakan satu proses tepercaya dan satu berkas SQLite privat per jaringan. Lindungi direktori dan cadangannya dengan enkripsi serta izin sistem operasi. Berkas memuat identitas akun dan transaksi yang sudah ditandatangani. Batasi akses ke proses layanan. Jangan menerima objek Python atau laporan JSON dari pengguna sebagai bukti deposit.

Contoh berikut memakai variabel yang disediakan aplikasi bursa.

```python
from research.exchange.sdk import Exchange

book = Exchange(db_path, {deposit_address: "customer-01", cold_address: None},
                hot_address, genesis=test_genesis_bytes,
                depth=confirmation_policy, max_age=max_tip_age_seconds)
if book.sync(primary_journal, witness_journal) != "synced":
    raise RuntimeError("Tahan semua operasi dan periksa perubahan rantai")
head = primary_journal.chain.entries[primary_journal.chain.tip]
print(book.coverage(head))
print(book.report("customer-01"))
```

- Sediakan dua ResearchJournal yang sudah disinkronkan dan divalidasi secara lokal. Pastikan sumber dan operator independen, jaringan benar, waktu sistem akurat, dan tingkat kerja memadai. SDK membandingkan tip, tinggi dan kerja kumulatif. SDK menolak dua koneksi ke berkas jurnal yang sama. Dua salinan jurnal dari satu operator tetap tidak membuktikan independensi. Jalankan sync setelah perubahan tip, dengan penulis jurnal dijeda. Pemindaian membaca ulang seluruh cabang aktif.
- Daftarkan seluruh alamat kustodi sejak awal. Nilai None menandai alamat internal. Alamat hot otomatis internal. Kebijakan dan registri melekat pada database. Registri yang tidak lengkap dapat menyebabkan salah kredit. Versi ini belum mendukung rotasi alamat secara langsung.
- Kredit hanya di buku lokal setelah ambang konfirmasi. Kunci unik memakai jaringan dalam kebijakan database serta txid dan indeks output. Transaksi yang memakai input kustodi dianggap internal seluruhnya. Uang kembalian, konsolidasi dan reward tidak dikreditkan. Jangan menggandakan kredit ke sistem lain dari setiap hasil report.
- Semua nilai memakai atom bilangan bulat. 100000000 atom sama dengan 1 MSV. available mengurangi semua reservasi. coverage menghitung aset kustodi termasuk yang belum jatuh tempo dan kewajiban yang belum dibayarkan di rantai. Surplus tidak menjamin likuiditas hot wallet. Gunakan head lokal yang sama persis.
- Ketidaksepakatan node, tip usang, kegagalan sinkronisasi atau kekurangan cadangan menahan operasi sampai sinkronisasi berhasil. Reorganisasi yang membatalkan kredit atau inklusi penarikan mempertahankan catatan terakhir yang konsisten dan mengunci buku untuk rekonsiliasi manual. Simpan bukti dan bandingkan arsip, saldo serta transaksi keluar sebelum pemulihan. Jangan menghapus database atau melepas reservasi otomatis.

## Penarikan

1. Aplikasi bursa mengautentikasi nasabah, menerapkan limit dan memeriksa tujuan. Panggil `book.reserve(request_id, customer, destination, atoms)`. ID harus unik secara global dan konsisten saat retry. False berarti reservasi sudah pernah dibuat. Periksa report sebelum melanjutkan.
2. Sistem persetujuan terpisah memeriksa instruksi lalu menandatangani satu transaksi dari hot wallet. SDK tidak menerima password atau private key. Panggil `book.approve(request_id, head, signed_transaction)`. SDK memverifikasi tanda tangan, input, jumlah, tujuan dan kembalian. Hanya satu transaksi keluar yang belum selesai boleh ditandatangani dalam buku ini. Jangan belanjakan input yang sama dari aplikasi lain.
3. Hanya setelah persetujuan operator, `book.submit(request_id, peer_client)` mengirim paket ke PeerClient. Gunakan timeout terbatas karena kunci tulis dipegang selama pengiriman. Jika hasil tidak diketahui, sinkronkan ulang dan periksa status. Hanya transaksi tersimpan yang sama dapat dikirim ulang pada tahap signed. ACK mengubah tahap menjadi sent. Konfirmasi blockchain menentukan included dan settled.
4. Status reserved, signed dan sent tidak kedaluwarsa otomatis. Jika pembayaran macet, hentikan proses terkait dan lakukan investigasi. Belum ada pembatalan otomatis, penggantian transaksi, atau konsolidasi multi-transaksi.

Sebelum peluncuran diperlukan audit akuntansi dan keamanan independen, integrasi signer terisolasi, autentikasi dan persetujuan berlapis di aplikasi bursa, prosedur pemulihan teruji, pengujian jaringan terpisah dengan RandomX nyata, serta penilaian kepatuhan. Jangan mengekspos metode modul langsung sebagai endpoint publik.

## Uji dua node dengan RandomX asli

Dari akar proyek, jalankan dengan Python 3.12 atau 3.13 dan paket engine resmi x64 untuk sistem operasi lokal.

    python -I -u research/exchange/two_nodes.py --archive /path/to/maxsave-engine-linux-x64.zip

Tanpa --archive, skrip mencari ZIP bertanda tangan di akar paket, checkout MAXSAVE di home, cache rilis, atau Downloads. Skrip memverifikasi tanda tangan manifest dan SHA-256 ZIP sebelum mengekstrak engine ke direktori sementara. Tidak perlu menjalankan miner desktop, membuka port publik atau menghubungkan Tailscale.

Dua jurnal dan dua proses RandomX berjalan di satu mesin. Node B mengambil blok dari A melalui HTTP loopback dan memverifikasi ulang. Kedua node memakai genesis acak yang sama, target uji mudah, kunci Ed25519 sementara dan dana uji. SDK menahan kredit saat tip berbeda, menunggu dua konfirmasi dan memeriksa saldo. Relay benar-benar berhenti, lalu pengujian menyimulasikan hilangnya respons setelah relay menerima transaksi. Pengiriman ulang harus menghasilkan satu pembayaran dan satu reservasi. Hasil akhir berupa 70 atom masuk, 40 keluar, 30 tersisa. Tinggi dan tip bervariasi.

Ini menguji pemulihan koneksi dan pembukuan lokal. Kedua node tetap berbagi mesin dan satu sumber blok. Pengujian ini tidak mengukur independensi operator, memvalidasi mainnet, atau menguji pengelolaan kunci produksi.

## Jalur koneksi dari Coin ke operator

Bagian `#exchange-kit` di [PWA Coin](https://coin.maxsave.workers.dev/#exchange-kit)
menyediakan perintah, tautan SDK dan sumber. Operasi bursa dijalankan
oleh aplikasi operator. Setelah checkout, dependensi dan ZIP resmi tersedia
lokal, demo dua node dapat dijalankan tanpa layanan Coin atau akun developer.

1. [two_nodes.py](two_nodes.py) memeriksa ZIP melalui manifest bertanda tangan,
   membuat genesis uji sementara, dua jurnal SQLite dan dua proses RandomX.
   PeerService mendengarkan di loopback pada port sementara di bawah `/api/v2/`.
2. [Exchange.sync](sdk.py) membandingkan jurnal utama dan saksi. Aplikasi
   operator harus menyediakan jurnal yang telah divalidasi. Jalankan sinkronisasi
   lagi setelah perubahan tip. Bila status tidak synced, tahan operasi.
3. Untuk penarikan uji, reserve mencatat permintaan dan approve memeriksa
   transaksi bertanda tangan. submit memakai peer yang disediakan operator.
   [PeerClient.publish_package](../../engine-v2/peer_v2.py) memanggil
   [broadcast](../../maxsave/public_mempool.py) melalui POST relatif
   `mempool`. Pengakuan relay menghasilkan sent. Periksa status permintaan
   yang sama setelah gangguan agar tidak membuat penarikan kedua.
4. Sync membaca inklusi dari jurnal dan menetapkan included atau settled
   sesuai kedalaman. Jika reorganisasi memicu hold, hentikan otomatisasi
   dan rekonsiliasi manual. Jangan mengkredit dari respons relay.

Dua proses lokal menguji interoperabilitas. Untuk penggunaan pihak ketiga
di testnet, operator perlu memverifikasi independensi sumber dan menyediakan
cadangan data sendiri. Demo tidak menguji layanan bursa publik.

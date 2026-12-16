# MAXSAVE Exchange Integration Kit 0.1

Prototipe lokal untuk tim integrasi. Basis kode MAXSAVE `c68524d4a21fbe6913cc978ee0365efbb2459aed`. Jalankan dari akar proyek. Paket mandiri berisi sumber Python yang diperlukan dan konfigurasi aktivasi. Tidak ada engine native, kunci, arsip pengguna atau fitur untuk mengirim dana dalam demo.

## Uji tanpa dana

Gunakan Python 3.12 atau 3.13 dengan backend cryptography yang mendukung ML-DSA-65. Instalasi dependensi memerlukan internet. Sesudah itu demo dan pengujian berjalan offline.

```sh
python3 -m venv .venv-kit
.venv-kit/bin/python -m pip install --only-binary=:all: -r requirements-online.txt
.venv-kit/bin/python research/exchange/demo.py
.venv-kit/bin/python -m unittest discover -s research/exchange -v
```

Di Windows gunakan `py -3.13` untuk membuat venv dan `.venv-kit\Scripts\python.exe` untuk perintah berikutnya.

Demo memakai domain genesis terpisah, kunci sementara, saldo sintetis 1 MSV dan aktivasi uji pada tinggi 2. Pengirim ML-DSA-65 mengirim 0,25 MSV ke alamat Ed25519 dalam simulasi. Basket menolak ID yang dipakai ulang dengan jumlah berbeda. Uji mengeksekusi validasi transaksi asli. Blok dan reorganisasi disimulasikan. Dua konfirmasi hanya contoh.

| Hasil | Interpretasi operator |
|---|---|
| pending | Output masuk belum mencapai ambang tinjau |
| review | Ambang tercapai. Periksa sumber, kepemilikan, transaksi internal dan kondisi jaringan |
| missing_hold | Output hilang dari pengamatan. Tahan proses dan periksa fork atau snapshot tertinggal |
| reincluded_hold | Output yang sama muncul di blok berbeda. Hitung ulang konfirmasi |
| depth_hold | Jumlah konfirmasi kembali di bawah ambang |

## Jalankan node sendiri

Di checkout lengkap, gunakan akun OS terpisah tanpa kunci kustodian, direktori data baru dan engine resmi yang sudah diverifikasi terhadap manifest rilis tepercaya. Contoh shell berikut membutuhkan variabel NATIVE dan dua URL HTTPS peer yang berakhiran /api/v2/. Tentukan sendiri dua operator independen. Jangan masukkan token dalam URL.

```sh
umask 077
.venv-kit/bin/python engine-v2/peer_daemon.py --native "${NATIVE:?}" --data-dir "$HOME/.msv-exchange-node" --port 18449 --peer "${PEER_A:?}" --peer "${PEER_B:?}" --secure-resume
```

Node mendengarkan loopback. Jangan buka API ke internet. Periksa tip dan cumulative work dari verifikasi lokal terhadap beberapa sumber independen. Jika sumber tertinggal, tidak sepakat, atau tidak dapat diverifikasi, tahan pemrosesan. Node dapat memakai bootstrap bawaan. Uji independensi dari infrastruktur pendiri secara terpisah sebelum integrasi produksi.

| API peer /api/v2/ | Kegunaan dan batas |
|---|---|
| GET status | Kesehatan, genesis, local_height, local_tip dan journal_sequence pada daemon. Gateway bisa memiliki skema berbeda |
| GET blocks?after=0 | Halaman jurnal termasuk kemungkinan cabang lain. Cursor bukan tinggi blok |
| GET branch?id=HASH | Telusuri cabang dari locator. Validasi hasil di node sendiri |
| GET block?id=HASH | Ambil satu blok berdasarkan ID |
| GET mempool?after=0 | Paket belum terkonfirmasi |
| POST mempool | Paket transaksi kanonik bertanda tangan. Respons penerimaan tidak menjamin penyelesaian. Demo tidak memanggilnya |

## Audit deposit dari arsip

Gunakan snapshot SQLite konsisten melalui SQLite backup API dari node sendiri. Hindari menyalin file aktif tanpa WAL. Lindungi alamat, histori dan laporan dari pengguna lain. Masukkan alamat publik saja. Gunakan engine yang diverifikasi secara independen karena --native mengeksekusi berkas pilihan operator.

```sh
umask 077
.venv-kit/bin/python research/exchange/exchange.py --journal "${SNAPSHOT:?}" --native "${NATIVE:?}" --address "${ADDRESS:?}" --depth "${DEPTH:?}" --min-height "${MIN_HEIGHT:?}" > report-01.json
```

Ulangi --address untuk beberapa alamat. Untuk snapshot selanjutnya tambahkan --previous report-01.json dan tulis ke report-02.json. Gunakan hanya hasil dengan exit code 0. Simpan laporan lama hingga laporan baru lengkap. Jangan gunakan file laporan sebagai database transaksi.

Scanner menyalin baris lab_blocks ke database sementara, melakukan replay dari genesis Online dan mengikuti active_path pilihan validator. Setiap output transaksi yang cocok diidentifikasi oleh genesis, txid dan indeks output. Satu MSV adalah 100.000.000 atom. Nilai atoms berupa string desimal bilangan bulat. Konfirmasi dihitung dari tinggi tip dikurangi tinggi inklusi ditambah satu. Output yang pernah dibelanjakan tetap terlihat. Reward mining tidak dihitung. Kembalian, konsolidasi dan transfer internal bisa ikut terlihat. Cocokkan dengan inventaris alamat dan daftar transaksi milik exchange untuk mencegah kredit palsu.

Perbandingan dua laporan menghasilkan changes. Perubahan tidak membuktikan reorganisasi. Snapshot lama, arsip terpotong atau daftar alamat berubah dapat memengaruhi hasil. Periksa berkas dan sumber secara independen. Setiap status hold tetap perlu penanganan manual meski entri muncul lagi. Tidak ada jurnal akuntansi persisten atau kredit otomatis. Min-height hanya batas bawah. Freshness selalu unknown. Keterbatasan validator lokal 10.000 entri termasuk genesis dan cabang berlaku. Replay penuh cocok untuk audit berkala, hindari polling berulang.

## Penarikan dan gerbang produksi

1. Pisahkan pencatatan saldo, persetujuan penarikan, penandatanganan dan penyiaran. Hindari memasang kunci pada relay.
2. Simpan request_id, aset, alamat, jumlah atom, reservasi saldo dan status secara atomik. Terapkan batas, pemeriksaan tujuan dan persetujuan independen.
3. Gunakan Basket sebagai referensi antrean lokal. Simpan seluruh dependensi konsolidasi dan txid pembayaran. Jika koneksi terputus, rekonsiliasi permintaan lama sebelum mengirim ulang.
4. Verifikasi transaksi di cabang aktif dan pantau perubahan setelah konfirmasi. Tahan transaksi bermasalah untuk tinjauan manual. Jangan membuat pembayaran pengganti otomatis.

Sebelum dana nyata diperlukan pengujian deposit dan withdrawal lintas node di jaringan terisolasi, replay RandomX arsip nyata, kebijakan konfirmasi berbasis risiko, penanganan perubahan cabang secara persisten, pemulihan bencana, penandatanganan offline yang diaudit dan tinjauan kepatuhan. Kit ini tidak memberikan otorisasi listing atau jaminan finalitas.

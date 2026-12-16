# Pengisian balik cache Coin

Program pendamping ini bersifat opsional. Daemon MAXSAVE tetap menjalankan validasi, sinkronisasi dan penemuan peer dengan pengaturan operator. Gunakan satu pendamping per node yang sudah sinkron dan tepercaya. Hindari mengaktifkan banyak pengirim bila satu operator sudah mencukupi. Setiap pengirim menambah beban baca dan dapat menghabiskan ruang cache bersama.

## MacBook · uji offline dari paket

Jalankan dari folder MAXSAVE-Backfill, menggunakan Python 3.12+ dengan dependensi requirements-online.txt yang sudah terpasang.

    "$HOME/MAXSAVE/.venv/bin/python" -I tests/test_relay_backfill.py -v

Tes membuat daemon HTTP sementara pada loopback dengan port acak, jurnal sementara, digest PoW simulasi dan Coin tiruan. Tes tidak mengaktifkan Funnel, tidak memasang daemon dan tidak memakai wallet. Folder engine-v2 dan maxsave dalam ZIP hanya untuk uji. Jangan salin ke direktori relay.

## iMac · dari akun mac di iMac

Pemasang khusus untuk LaunchDaemon org.maxsave.relaymsv-peer yang sudah ada, UID 503, Python framework 3.12 dan port lokal 18444. Salin paket ke iMac, ekstrak, buka Terminal di iMac dan jalankan dari folder paket. Gunakan Screen Sharing privat jika bekerja jarak jauh. Tidak perlu SSH atau perubahan konfigurasi Funnel.

    cd "$HOME/Downloads/MAXSAVE-Backfill"
    PY=/Library/Frameworks/Python.framework/Versions/3.12/bin/python3.12
    "$PY" -I scripts/imac_backfill.py check

Periksa hasilnya. tip present berarti tip yang dilaporkan lokal ada di cache. preview N blocks menunjukkan jumlah maksimum pada putaran pertama. HOLD berarti periksa dulu layanan dan koneksi. Setelah yakin node sinkron dan cabang sesuai, instalasi berikut memberi izin publikasi otomatis ke Coin.

    "$PY" -I scripts/imac_backfill.py install
    "$PY" -I scripts/imac_backfill.py status

Status menyertakan laporan lokal terakhir jika sudah tersedia. Periksa timestamp. Jika perlu, jalankan check kembali untuk melihat apakah masih ada selisih. Untuk menghentikan dan menonaktifkan hanya pendamping:

    "$PY" -I scripts/imac_backfill.py disable

Pemasang menyimpan kode dalam plist tersendiri milik root dan menjalankannya sebagai relaymsv. Penonaktifan memindahkan plist pendamping ke ekstensi .disabled. Tidak mengubah LaunchDaemon relay atau bridge. Status lokal ditulis ke backfill-status.json di sebelah jurnal. Jangan membuka akses publik ke folder ini.

## Operator komunitas

Skrip mandiri scripts/relay_backfill.py hanya memerlukan Python standar. Sesuaikan path dan port dengan daemon sendiri. Contoh untuk scripts/community-relay.py:

    python3 -I scripts/relay_backfill.py --port 18449 --journal "$HOME/.maxsave-public-relay/v2.sqlite3"

Tanpa flag, hanya satu pemeriksaan tanpa POST. Tambahkan --watch --publish untuk proses berulang dengan publikasi. Ctrl+C menghentikan pendamping. --report menyimpan status terakhir. Pada Windows gunakan py -3.13 dan path jurnal yang sesuai. Jika relay menggunakan bind LAN khusus tanpa loopback, konfigurasi itu tidak didukung. Jangan mengarahkan pendamping ke port bridge bertoken.

## Batas dan perilaku

- Periksa genesis dan status, lalu telusuri cache dari belakang hingga dua halaman per putaran. Cocokkan ID dengan branch locator lokal dan byte jurnal lewat SQLite mode baca saja. Jika terlalu banyak cabang lain, pencarian berlanjut pada putaran berikutnya.
- Verifikasi hash header, payload, urutan induk dan kesesuaian tip lokal. Hanya kirim blok publik yang sudah diterima node lokal. Pendamping mengandalkan validasi node tepercaya. Tidak mengulang RandomX atau membuktikan kesepakatan jaringan global. Cabang lokal yang tertinggal atau reorganisasi di tengah pengiriman tetap dapat menyisakan blok samping di cache.
- Tunggu acak sebelum publikasi dan cek cursor kembali untuk mengurangi pengiriman serentak. Maksimum delapan POST, jeda minimal satu detik antarpengiriman per proses. Baca ulang hasil. Coin saat ini menolak induk yang tidak dikenal dan mengabaikan duplikat berdasarkan ID. Tidak ada jaminan satu permintaan saja jika ada perlombaan atau timeout.
- Sukses kirim menunggu 60 detik. Tip yang sudah tercakup diperiksa lokal tiap 120 detik, pemeriksaan Coin diulang setelah sekitar 15 menit bila tip tetap. Kesalahan berulang meningkatkan jeda hingga 30 menit. HTTP 429/507 menunggu minimal 15 menit. Cache penuh menunggu satu jam. Ada tambahan acak 0–15 detik.
- Batas 4.096 Coin tetap berlaku. Tidak menghapus atau mengganti data lama. Saat penuh, kegagalan menemukan peer, jaringan lambat, batas indeks node maupun kuota layanan tetap bisa mempengaruhi sinkronisasi. Pendamping tidak mengubah mekanisme failover klien.

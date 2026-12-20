# MAXSAVE — kemandirian jaringan

## Cara menguji

Jalankan dari checkout yang sudah memiliki paket engine resmi terverifikasi.
Gunakan satu proses miner per direktori. Perintah di bawah adalah alternatif.
Ganti ALAMAT dengan alamat publik. Contoh terakhir membutuhkan peer mandiri
yang benar-benar tersedia di port 18444 dan port lokal 18445 yang kosong.

```sh
.venv/bin/python scripts/profile_miner.py --mine ALAMAT --threads 1 --hemat
.venv/bin/python scripts/profile_miner.py --mine ALAMAT --threads 1 --overlap
.venv/bin/python scripts/profile_miner.py --mine ALAMAT --threads 1 --overlap --peer http://127.0.0.1:18444/api/v2/ --serve-peer 18445
```

Mode overlap tanpa peer memakai kebijakan hemat cloud. Untuk jaringan mandiri,
gunakan --peer berulang atau --peer-seeds dengan berkas JSON berisi daftar URL.
Jalur mandiri memerlukan ZIP lokal yang lolos pemeriksaan rilis, mematikan
telemetri cloud, dan tidak mengunduh engine. Pengguna bertanggung jawab atas
independensi endpoint, DNS dan infrastruktur di balik nama yang dipilih.
Listener hanya di loopback. Layanan HTTPS eksternal perlu dikonfigurasi pemilik
jika perangkat lain ingin mengaksesnya. Hindari meneruskan port mentah ke internet.

Tambahkan --gossip pada mode mandiri untuk menghubungi calon peer publik HTTPS
dan berbagi hint melalui listener. Alamat tujuan dapat melihat IP pemohon.
Alamat konfigurasi privat tidak diiklankan otomatis. Pertukaran ini memerlukan
setidaknya satu peer HTTPS yang mendukung /peers atau hint lokal yang valid.
Maksimal dua slot tambahan dengan total delapan alamat. Semua alamat hasil
discovery harus lolos pemeriksaan jaringan dan status. Hanya blok yang diterima
journal lokal boleh mengubah chain. Ketika sumber utama gagal, peer hasil
discovery dapat menyediakan blok. Pengiriman persisten tetap ditujukan kepada
peer konfigurasi. Untuk pertukaran dua arah, konfigurasi endpoint yang dapat
saling dijangkau. --resume-offline hanya untuk journal lokal yang sudah valid.
Miner baru tidak dapat mengetahui chain terbaru saat benar-benar terisolasi.

Untuk mengumumkan alamat layanan HTTPS milik sendiri, tambahkan --announce-url
bersama --gossip dan --serve-peer. Ini membagikan URL ke maksimum dua seed
HTTPS konfigurasi sekitar setiap sepuluh menit dan ke pembaca daftar peer.
Tidak membuat tunnel, firewall rule atau port publik secara otomatis.

Opsional --asn-map memakai JSON lokal, misalnya {"192.0.0.0/16":64512}.
Hanya prefix IPv4 /16 dan IPv6 /32 atau lebih luas, maksimum 4096 entri.
Kelompok merupakan preferensi pemilihan, bukan bukti pemilik jaringan.
Tidak ada permintaan lookup ASN. Data operator bisa kedaluwarsa.

Status dan halaman pertama mempool diminta sekitar satu detik sebelum jadwal.
Respons berumur di atas tiga detik tidak dipakai. Timeout tetap dapat memblokir
polling jika respons belum selesai. Pemeriksaan cabang, validasi, dan SQLite
tetap serial. Pengiriman menggunakan batch berurutan hingga delapan blok per
endpoint. Hanya ID tepat yang diakui pada flush berikutnya. Berhenti sebelum
flush mempertahankan antrean untuk percobaan ulang. Waktu kirim di profiler
mengukur waktu tunggu thread utama, bukan durasi transfer di thread jaringan.

## Bukti dan batas

Uji loopback dengan dua blok historis dan RandomX asli serta tes dengan proof uji menghubungkan dua journal, memvalidasi blok,
mengirim balik blok berikutnya dan mengecek ACK. Uji latensi sintetis dengan
12 polling, 6 cek mempool dan jeda respons 25 ms menghasilkan 72, 33 dan 33
request untuk standar, hemat dan overlap. Waktu tunggu pemanggil dalam satu
percobaan masing-masing 1,816, 0,831 dan 0,152 detik. Waktu kerja simulasi
80 ms per putaran tidak dihitung. Hasil ini tidak memprediksi H/s MacBook.

```sh
python3 -B -m unittest discover -s tests -p test_peer_pipeline.py
python3 scripts/verify_peer_pipeline.py --native ./maxsave-rx-light
python3 scripts/relay_simulation.py
python3 scripts/relay_simulation.py --online 10
python3 scripts/relay_simulation.py --online 10 --attempts 48
```

Simulasi satu pengumuman, kontak acak terarah, seed 230, satu juta node.
Semua online menjangkau 999.657 node. Dengan 100.555 online dan delapan
percobaan hanya empat terjangkau. Mengganti kontak gagal sampai 48 percobaan
demi maksimal delapan penerima aktif mencapai 99.666 dengan 4.708.041 percobaan.
Ini analisis sensitivitas satu seed. Tidak ada trafik publik, ukuran paket,
latensi fisik, NAT, validasi PoW atau lawan adaptif dalam model.
Jangan jadikan jumlah percobaan itu pengaturan produksi.

## Register 70 pekerjaan

Kode berarti jalur tersedia dalam lingkup yang disebut. Parsial berarti
masih ada batas yang ditulis pada baris itu. Uji berarti bukti terbatas pada
fixture atau simulasi. Terbuka berarti belum diterapkan. Lokasi uji Python
mengacu ke tests/test_NAMA.py. Tidak ada klaim kebal Sybil atau eclipse.

| ID | Lingkup | Status | Bukti atau syarat berikutnya |
|---:|---|---|---|
| 1 | Database peer | Parsial | Hint tujuh hari, penalti aktif tersimpan di mode gossip, skor positif di RAM |
| 2 | P2P utama | Parsial | --peer atau --peer-seeds, belum default |
| 3 | Bootstrap opsional | Kode | Mode mandiri memerlukan seed dan ZIP lokal |
| 4 | Dua arah | Parsial | Listener loopback, belum kanal persisten |
| 5 | Overlap | Parsial | peer_pipeline, validasi dan catch-up tetap serial |
| 6 | Pengumuman blok | Parsial | Push blok dari outbox, pembacaan masih polling |
| 7 | Gossip transaksi | Parsial | peer_mempool_gossip, belum push inventory |
| 8 | Antrean persisten | Kode | peer_delivery, peer_outbox, peer_pipeline |
| 9 | Tanpa pusat | Uji | Dua journal loopback, perlu jaringan lintas perangkat |
| 10 | LAN dan manual | Parsial | peer_bootstrap, LAN manual, belum autodiscovery |
| 11 | Subnet | Kode | peer_policy, preferensi /16 dan /32 |
| 12 | ASN | Parsial | Peta lokal opsional dan kasar |
| 13 | Peer baru dan teruji | Parsial | Promosi berdasar tip lokal, belum bucket persisten |
| 14 | Anchor | Parsial | Dua hint teruji, cek ulang tiap startup |
| 15 | Acak | Parsial | Acak sumber dan daftar pada --gossip |
| 16 | Rotasi | Kode | peer_policy dan giliran perbandingan |
| 17 | Kuota koneksi | Parsial | PeerService admission dan pool keluar terpisah |
| 18 | Work | Kode | Journal dan peer_locator, tidak ada voting |
| 19 | Stagnasi | Parsial | Deteksi tertinggal relatif, belum ambang waktu adaptif |
| 20 | Konsentrasi | Kode | peer_policy dan peer_pipeline |
| 21 | Karantina | Parsial | Kesalahan identitas tertentu, sementara |
| 22 | Proteksi discovery | Parsial | Batas ukuran, genesis, TLS, pemeriksaan IP dan TTL |
| 23 | Pemulihan isolasi | Parsial | Rotasi seed, jeda adaptif saat peer gagal, pengiriman tetap ke seed |
| 24 | Waktu | Parsial | Validasi timestamp lokal, perlu uji clock drift |
| 25 | Reuse koneksi | Terbuka | Ukur keep-alive dan penutupan timeout |
| 26 | Heartbeat adaptif | Terbuka | Belum ada kanal persisten |
| 27 | Inventory | Parsial | Tip dan sequence menekan halaman kosong |
| 28 | Deduplikasi | Kode | ID blok dan paket, ACK per peer |
| 29 | Penggabungan request | Parsial | Satu prefetch per route per siklus |
| 30 | Bandwidth | Terbuka | Batas byte per detik per perangkat |
| 31 | Batas memori | Parsial | Batch, deadline, halaman dan worker dibatasi |
| 32 | Audit adaptif | Parsial | history_audit resource_pause dan throttle |
| 33 | Prioritas blok | Parsial | Antrean berurutan, belum prioritas dinamis |
| 34 | Hashrate efektif | Kode | profile_miner, target 90% belum terukur |
| 35 | Checkpoint 60 | Kode | rolling_audit |
| 36 | Berbagi snapshot | Parsial | ledger_snapshot, wajib basis tepercaya |
| 37 | Segmen 10.000 | Kode | rolling_exchange, belum batas nyata |
| 38 | Multi-sumber | Parsial | Rotasi dan failover dengan batas tepercaya |
| 39 | Audit latar | Kode | rolling_audit dan restart MacBook |
| 40 | Pruning | Parsial | archive_operations, kebijakan otomatis terbatas |
| 41 | Rollback | Parsial | Bandingkan slot, rollback seluruh disk belum terdeteksi |
| 42 | Listrik mati | Parsial | SQLite dan file atomik, belum uji daya fisik |
| 43 | Replika arsip | Terbuka | Perlu operator node independen sukarela |
| 44 | State commitment | Kajian | PEER_RESILIENCE.md, tanpa perubahan konsensus |
| 45 | WebRTC | Terbuka | Perlu signaling dan pertimbangan privasi |
| 46 | Multi-gateway persisten | Parsial | gateways.mjs mendukung beberapa URL |
| 47 | Pemilihan gateway | Parsial | Failover, keragaman belum terbukti |
| 48 | Cache mobile | Parsial | Hint kesehatan sesi, belum direktori mandiri |
| 49 | Resume mobile | Parsial | chainstate-cache.test.mjs |
| 50 | Baterai dan data | Parsial | worker-policy.test.mjs, belum kuota data |
| 51 | Lintas tab | Terbuka | Koordinasi pembaca dan writer origin yang sama |
| 52 | Mobile tanpa Cloudflare | Terbuka | Perlu distribusi aplikasi dan gateway alternatif |
| 53 | Telemetri terdistribusi | Parsial | public_telemetry, jalur publik masih satu origin |
| 54 | Terpisah dari konsensus | Kode | desktop_telemetry dan mode independen |
| 55 | Pseudonim | Kode | Identitas telemetry lokal |
| 56 | Retensi | Kode | public-telemetry-edge.test.mjs |
| 57 | Laporan palsu | Parsial | Tanda tangan dan kuota tidak membuktikan H/s |
| 58 | Korelasi IP | Parsial | Telemetry off mode mandiri, peer masih melihat IP |
| 59 | Monitor mandiri | Parsial | API monitor lokal, UI publik masih terpusat |
| 60 | Tiga layanan mati | Uji | peer_pipeline, tanpa HTTP pusat di loopback |
| 61 | Miner baru | Uji | Journal kosong menarik blok dari peer |
| 62 | Banyak peer mati | Uji | relay_simulation, perbandingan anggaran retry |
| 63 | Banyak identitas | Parsial | Uji kelompok subnet dan ASN, belum model adaptif |
| 64 | Isolasi | Parsial | Seed hilang dan fallback, belum isolasi seluruh jalur |
| 65 | Partisi | Parsial | rolling_exchange dan pemulihan fork |
| 66 | Korupsi | Uji | ledger_snapshot, miner_progress dan rolling_exchange |
| 67 | Mati saat simpan | Parsial | Slot rusak dan fallback, belum chaos test |
| 68 | Startup massal | Uji | Distribusi waktu mulai sintetis |
| 69 | 10 ribu sampai sejuta | Uji | relay_simulation, hanya penyebaran inventory |
| 70 | Pertumbuhan | Parsial | journal_growth, belum soak test multi-tahun |

## Pengukuran lokal yang dapat diulang

Jalankan `PYTHONPATH=tests:engine-v2:. python -B tests/benchmark_peer_wait.py`
untuk 12 siklus sinkronisasi dan 6 pembacaan mempool. Dengan jeda buatan
25 ms per permintaan dan 80 ms kerja per siklus, waktu tunggu thread utama
pada satu pengujian mencapai 1,816 detik (72 permintaan), 0,831 detik
(hemat, 33) dan 0,152 detik (overlap, 33). Hasil bergantung pada penjadwalan
thread dan belum mengukur hashrate perangkat nyata.

Pada simulasi satu pemberitahuan untuk satu juta node dengan seed 230,
`python -B scripts/relay_simulation.py` menjangkau 999.657 node saat semua aktif.
Dengan `--online 10` hanya 4 dari 100.555 node aktif terjangkau. Menambah
`--attempts 48` menjangkau 99.666 dengan 4.708.041 percobaan pengiriman.
Angka ini menggambarkan biaya pencarian ulang dalam model acak sederhana.
Tidak ada lalu lintas internet atau perubahan parameter produksi.

### Pemulihan peer desktop dalam mode gossip

Setiap putaran membaca daftar dari maksimal dua seed konfigurasi. Semua seed
mendapat giliran sebelum siklus acak berikutnya. Pemeriksaan status untuk
kandidat tetap dibatasi delapan per putaran. Kandidat yang tidak menjawab
melepas slot setelah putaran selesai. Jeda sebelum percobaan berikutnya dimulai
pada 90–110 detik dan berlipat sampai 720–880 detik. Catatan jeda hanya di RAM
dan dibatasi 64 alamat. Kegagalan sementara tidak dihitung sebagai blok palsu.
Jika semua pemeriksaan gagal, cache di disk dipertahankan sesuai masa berlaku.
Identitas baru bisa menghindari jeda per alamat. Keragaman jaringan dan
pemeriksaan blok lokal tetap diperlukan.

### Reputasi lokal setelah restart

Dalam mode desktop `--gossip`, miner menyimpan blokir aktif setelah pelanggaran
berulang ke `independent-peer-hints.penalties.json` di direktori lokal miner.
Berkas memuat URL publik, hitungan, waktu kedaluwarsa dan identitas jaringan.
Penulisan atomik terjadi saat isi berubah pada akhir putaran penemuan peer.
Jika miner keluar sebelum putaran selesai, perubahan terakhir bisa hilang.
Batasnya 64 alamat, 64 KiB dan 24 jam. Cache rusak, waktu simpan di masa depan
atau jaringan berbeda diabaikan. Timeout tetap ditangani terpisah di RAM.

Daftar dari seed konfigurasi mendapat giliran sebelum tawaran masuk dalam
setiap putaran pemilihan kandidat. Alamat yang diblokir dilewati saat meminta
daftar dari peer hasil penemuan. Reputasi positif harus dibangun ulang lewat
verifikasi lokal. Pergantian URL bisa menghindari penalti dan satu pengelola
bisa memakai beberapa subnet. Uji konsentrasi sintetis hanya menunjukkan
pemulihan saat ada sumber lain yang memberikan alamat dari grup berbeda.

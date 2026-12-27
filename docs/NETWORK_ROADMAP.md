# MAXSAVE — kemandirian jaringan
Lihat [bukti A, B dan C](ABC_FIELD.md) untuk hasil uji dan batasannya.


[Petunjuk uji dua perangkat dan pemulihan multisumber](OFFLINE_RECOVERY.md)

## Bukti tambahan #53, #59, #68 dan #69

[Uji distribusi dan kapasitas](MESH_FIELD.md#trial-telemetri-komunitas-53-59)
mencakup dua relay loopback, deduplikasi, kehilangan satu relay, pengamatan
publik dan simulasi hingga satu juta identitas. Uji operator terpisah,
cakupan jaringan, trafik WAN dan biaya aktual masih terbuka.

## P0 desktop

[Reproduksi dan batas uji P0](P0_MESH.md)

Jalur baru ada di `scripts/mesh_miner.py`. Proses ini mengutamakan P2P dan
berhenti jika tidak ada seed lokal. Perintah lama `maxsave.online` tetap
tersedia dengan perilaku rilis sebelumnya. Siapkan ZIP engine terverifikasi.
Contoh pertama membaca daftar URL JSON dari
`~/.maxsave-discovery/peer-seeds-v2.json`. Ganti ALAMAT dengan alamat publik.

```sh
.venv/bin/python scripts/mesh_miner.py --mine ALAMAT --threads 1 --peer-kib 1024
.venv/bin/python scripts/mesh_miner.py --mine ALAMAT --lan
python3 -B -m unittest discover -s tests -p test_desktop_mesh.py
```

Untuk mencari layanan otomatis, instal paket opsional dengan
`.venv/bin/python -m pip install zeroconf==0.132.2` dan gunakan `--browse-lan`.
Opsi ini mengirim kueri multicast DNS-SD IPv4 untuk `_maxsave._tcp.local.`
saat startup, menerima maksimal dua nama maxsave.local atau maxsave-NAMA.local
pada port 8443 dan mengabaikan TXT. Gunakan hanya di LAN yang dipilih sendiri.
OS harus bisa meresolusi nama tersebut. Pemilik jaringan perlu menyediakan
layanan HTTPS dengan sertifikat tepercaya. Pencarian telah diuji dengan iklan
DNS-SD di loopback. Sambungan dua komputer fisik masih perlu diuji.

Dengan `--lan`, resolver sistem mencari maxsave.local pada port 8443.
Koneksi memerlukan IPv4 privat dan sertifikat HTTPS yang dipercaya OS untuk
nama tersebut. Perlu penyedia layanan LAN yang sudah mengiklankan nama ini.
Tidak ada pemindaian subnet atau pembukaan port otomatis. Gunakan URL eksplisit
untuk nama lain. Pada profil mandiri, `--serve-peer` mengaktifkan penerusan
paket transaksi yang diterima listener ke peer konfigurasi setelah validasi.
Saat semua sumber utama gagal, `--gossip` juga dapat mengirim blok publik
tertunda ke peer HTTPS yang induk bloknya sudah diverifikasi lokal. Ini dapat
mengungkap hubungan IP dan blok. Hanya ACK konfigurasi menghapus antrean asal.

Batas `--peer-kib` berlaku per proses, 16 sampai 65.536 KiB/detik, default
1.024. Token mengukur payload aplikasi dengan burst sebesar nilai terbesar
antara jatah sedetik dan 931.072 byte. Listener dan discovery berbagi jatah.
Header, DNS, TLS dan trafik gagal tidak seluruhnya terhitung. Respons discovery
ditagih sesudah diterima. Ini bukan pembatas jaringan di tingkat OS.
Kalau kuota habis, request ditolak atau dicoba lagi kemudian.
Maksimal delapan operasi keluar ke peer konfigurasi, satu slot dicadangkan
untuk pengiriman blok. Listener menyimpan sampai delapan koneksi GET idle.
Antrean event dan cache transaksi masing-masing dibatasi 64 paket atau 4 MiB
payload terserialisasi. Angka ini tidak mencakup RAM seluruh proses.
POST ditutup setelah respons. Peer lama tetap dapat menutup tiap request.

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
Launcher memakai prefix terpanjang pada IP TLS, maksimum 4096 entri lokal.
Tanpa kecocokan, gunakan grup IPv4 /16 atau IPv6 /32.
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

Uji loopback dua proses dengan dua blok historis dan RandomX asli serta tes dengan proof uji menghubungkan dua journal, memvalidasi blok,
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

Rekap bukti implementasi dan pengujian. Setiap nomor hanya
dihitung sekali. [Panduan lapangan](MESH_FIELD.md) mencakup iMac, Windows
dan MacBook. Jumlah ini menunjukkan jenis bukti yang tersedia.

| Status | Jumlah | Nomor |
|---|---:|---|
| Kode | 44 | 1–8, 10–39, 41, 43, 54–56, 64 |
| Parsial | 9 | 42, 45, 47, 50, 52–53, 58–59, 67 |
| Uji | 16 | 9, 40, 46, 48–49, 51, 57, 60–63, 65, 66, 68–70 |
| Kajian | 1 | 44 |


Kode berarti jalur tersedia dalam lingkup yang disebut. Parsial berarti
masih ada batas yang ditulis pada baris itu. Uji berarti bukti terbatas pada
fixture atau simulasi. Terbuka berarti belum diterapkan. Lokasi uji Python
mengacu ke tests/test_NAMA.py. Tidak ada klaim kebal Sybil atau eclipse.

| ID | Lingkup | Status | Bukti atau syarat berikutnya |
|---:|---|---|---|
| 1 | Database peer | Kode | Dua cache alamat, TTL tujuh hari, penalti aktif, skor wajib dihitung ulang |
| 2 | P2P utama | Kode | Launcher mesh mandiri, jalur rilis lama tetap tersedia |
| 3 | Bootstrap opsional | Kode | Mode mandiri memerlukan seed dan ZIP lokal |
| 4 | Dua arah | Kode | HTTP dua arah via listener loopback dan GET persisten, akses luar butuh HTTPS |
| 5 | Overlap | Kode | Prefetch status, mempool dan maksimal dua halaman blok. Validasi tetap serial |
| 6 | Pengumuman blok | Kode | Outbox dan penerusan tip baru, polling cadangan untuk pemulihan |
| 7 | Gossip transaksi | Kode | Push paket tervalidasi dari listener, deduplikasi 64 ID dan revisi mempool |
| 8 | Antrean persisten | Kode | peer_delivery, peer_outbox, peer_pipeline |
| 9 | Tanpa pusat | Uji | Seed lokal dan pemulihan checkpoint di OFFLINE_RECOVERY.md. Uji fisik tertunda |
| 10 | LAN dan manual | Kode | DNS-SD opsional, nama lokal atau URL manual, TLS wajib di LAN |
| 11 | Subnet | Kode | peer_policy, preferensi /16 dan /32 |
| 12 | ASN | Kode | Peta lokal prefix terpanjang pada IP TLS, fallback subnet |
| 13 | Peer baru dan teruji | Kode | Cache tried terpisah maksimal delapan peer berdasarkan validasi lokal |
| 14 | Anchor | Kode | Muat ulang kandidat teruji tanpa mengimpor kepercayaan atau suara |
| 15 | Acak | Kode | SystemRandom pada seed, kandidat, daftar dan cache tried |
| 16 | Rotasi | Kode | peer_policy dan giliran perbandingan |
| 17 | Kuota koneksi | Kode | Batas operasi keluar, pool idle dan admission masuk |
| 18 | Work | Kode | Journal dan peer_locator, tidak ada voting |
| 19 | Stagnasi | Kode | Empat interval adaptif dari perubahan tip lokal |
| 20 | Konsentrasi | Kode | peer_policy dan peer_pipeline |
| 21 | Karantina | Kode | Karantina sementara untuk pelanggaran yang dikenali, TTL maksimal 24 jam |
| 22 | Proteksi discovery | Kode | Penyaringan IP publik, TTL, batas respons dan kandidat, sumber diblokir dilewati |
| 23 | Pemulihan isolasi | Kode | Relay blok tertunda ke peer terverifikasi saat seed gagal, perlu jalur independen |
| 24 | Waktu | Kode | Uji loncatan jam 90 detik dan kembali stabil. Jam peer tidak mengatur waktu lokal |
| 25 | Reuse koneksi | Kode | Reuse GET dan kedaluwarsa socket idle. POST tidak diulang otomatis |
| 26 | Heartbeat adaptif | Kode | Polling adaptif 5–15 detik dan rekonsiliasi berkala |
| 27 | Inventory | Kode | Tip, sequence dan revisi mempool, pembacaan ulang setelah 60 detik |
| 28 | Deduplikasi | Kode | ID blok dan paket, ACK per peer |
| 29 | Penggabungan request | Kode | GET identik berbagi satu Future pada jalur konfigurasi |
| 30 | Bandwidth | Kode | Token payload per proses dan giliran checkpoint per label operator opsional. Trafik OS belum dihitung |
| 31 | Batas memori | Kode | Batas frame, halaman, worker, sesi dan antrean. Uji 256 paket maksimal |
| 32 | Audit adaptif | Kode | Throttle adaptif per batch audit, tetap validasi semua proof |
| 33 | Prioritas blok | Kode | Pool pengiriman terpisah, cadangan slot blok dan urutan ancestor |
| 34 | Hashrate efektif | Kode | Linux ringan saat audit 3.240 blok, waktu mining aktif 98,23%. Uji lanjutan --compare-after mencapai 106,03% dari laju pascaaudit pada satu sesi Linux. Lihat [hasil lokal](OFFLINE_RECOVERY.md#audit-penuh-sambil-mining) |
| 35 | Checkpoint 60 | Kode | rolling_audit |
| 36 | Berbagi snapshot | Kode | Pemulihan potongan terkompresi bergiliran dengan pin rilis dan pemeriksaan batas per peer |
| 37 | Segmen 10.000 | Kode | rolling_exchange, belum batas nyata |
| 38 | Multi-sumber | Kode | mesh_restore bergilir per rentang, fallback sumber tunggal dan batas terverifikasi |
| 39 | Audit latar | Kode | rolling_audit dan restart MacBook |
| 40 | Pruning | Uji | [Simulasi 7/30 hari](ABC_FIELD.md#simulasi-durability-7-dan-30-hari) mempertahankan cache 10.000 bukti terbaru, outbox dan jurnal setelah tiga jadwal terhalang penulis aktif |
| 41 | Rollback | Kode | Guard eksternal memeriksa checkpoint sebelum replikasi selama volume tetap utuh |
| 42 | Listrik mati | Parsial | Uji crash proses pada guard, jurnal dan cache. [Uji daya fisik iMac](TRIAL_HISTORY.md) lulus pada SQLite sintetis. Jalur jurnal produksi masih terbuka |
| 43 | Replika arsip | Kode | watch-replica dan uji RandomX dua proses melalui loopback |
| 44 | State commitment | Kajian | Vektor Python dan browser di luar konsensus |
| 45 | WebRTC | Parsial | Audit manual 1–8 blok berurutan via RTCDataChannel, tanpa impor ke chain aktif |
| 46 | Multi-gateway persisten | Uji | Paket memuat 1–4 URL tetap. WebKit membuka tab baru dan memilih gateway cadangan yang berhasil pada sesi sebelumnya |
| 47 | Pemilihan gateway | Parsial | Failover mengutamakan label operator berbeda bila tersedia lalu host berbeda yang tidak baru gagal, independensi operator belum terbukti |
| 48 | Cache mobile | Uji | Riwayat gateway lokal 15 menit, dibatasi pada daftar URL paket. WebKit memakai kembali checkpoint gateway cadangan |
| 49 | Resume mobile | Uji | WebKit menutup tab, membuka tab baru pada profil yang sama, dan melanjutkan hashing di tinggi 3.240 setelah cek batas checkpoint dengan replay nol frame. [Safari iPhone](MOBILE_WAN_TRIAL.md#hasil-safari-iphone-12) juga lulus Stop/Start dan penerimaan relay |
| 50 | Baterai dan data | Parsial | Worker kedua dilepas saat hemat data atau baterai ≤30% tanpa pengisian, berhenti ≤20% bila API tersedia. Perlu ukur konsumsi nyata |
| 51 | Lintas tab | Uji | Dua tab pada origin yang sama menguji penolakan tab kedua dan pengambilalihan setelah sesi lama selesai. CI mencakup Web Locks pada browser yang mendukung dan fallback BroadcastChannel. Penangguhan tab tetap bergantung platform |
| 52 | Mobile tanpa Cloudflare | Parsial | [Chromium dan WASM asli](TRIAL_HISTORY.md) lulus startup serta reload dengan dua gateway HTTPS loopback bergantian gagal. [PR #276](TRIAL_HISTORY.md) menambah riwayat 3.386 frame dan pergantian saat mining. [Safari iPhone](MOBILE_WAN_TRIAL.md#hasil-safari-iphone-12) menambah bukti hashing, perpindahan gateway dan penerimaan relay dalam satu tailnet. Bukti operator berbeda masih terbuka |
| 53 | Telemetri terdistribusi | Parsial | Relay opt-in berbagi batas kirim 15 detik. monitor_relays.mjs mengambil hingga empat halaman publik otomatis, belum uji lintas operator |
| 54 | Terpisah dari konsensus | Kode | desktop_telemetry dan mode independen |
| 55 | Pseudonim | Kode | Identitas telemetry lokal |
| 56 | Retensi | Kode | public-telemetry-edge.test.mjs |
| 57 | Laporan palsu | Uji | Fixture lintas label menguji tanda tangan yang diubah, konflik pada waktu sama, deduplikasi, ambang H/s dan jumlah operator yang mengamati laporan. H/s tetap dilaporkan miner |
| 58 | Korelasi IP | Parsial | [CLI monitor](ABC_FIELD.md) menyaring snapshot publik secara lokal tanpa mengirim alamat wallet. Monitor web masih memakai pencarian pada rute pertama. Relay tetap melihat IP koneksi |
| 59 | Monitor mandiri | Parsial | Statistik dan grafik publik memakai batas waktu per gateway dan fallback setelah validasi. Perlu uji operator nyata |
| 60 | Tiga layanan mati | Uji | verify_mesh_startup --peer-only, socket Python dibatasi ke port uji lokal, satu atau dua peer aktif |
| 61 | Miner baru | Uji | Jurnal kosong, ukur waktu dari launcher sampai batch pertama di OFFLINE_RECOVERY.md |
| 62 | Banyak peer mati | Uji | Uji penolakan koneksi dan pemutusan respons di tengah transfer dua relay. Timeout WAN belum diukur |
| 63 | Banyak identitas | Uji | Uji rotasi alias dengan dan tanpa anchor, grup teramati tidak menjamin operator berbeda |
| 64 | Isolasi | Kode | Deteksi kehilangan jalur dan pemicu pencarian ulang di mesh desktop |
| 65 | Partisi | Uji | Simulasi pemulihan cabang menurut kerja setelah partisi |
| 66 | Korupsi | Uji | ledger_snapshot, miner_progress dan rolling_exchange |
| 67 | Mati saat simpan | Parsial | Crash guard, publikasi, pemangkasan, cache bootstrap dan transaksi progres, kandidat serta bukti audit diuji, belum semua penulis |
| 68 | Startup massal | Uji | Simulasi antrean FIFO selama 60 detik dan 24 jam, lihat OFFLINE_RECOVERY.md |
| 69 | 10 ribu sampai sejuta | Uji | relay_simulation dan startup_capacity, tanpa beban jaringan nyata |
| 70 | Pertumbuhan | Uji | [Simulasi 7/30 hari](ABC_FIELD.md#simulasi-durability-7-dan-30-hari) berakhir di 10.081 dan 43.201 baris jurnal. Cache akhir sama pada beban uji |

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

### Uji paket mobile mandiri

Gunakan hasil kompilasi lokal tepercaya dari build mobile standar. Direktori build harus memuat mobile-probe.js, mobile-probe.wasm, online-wallet-policy.mjs, RandomX-LICENSE, SoftFloat-LICENSE dan icon-180.png.

```sh
python3 research/mobile-miner/package-mesh.py --compiled ./build --output ./site \
  --gateway https://a.example --gateway https://b.example --session-mib 64
```

Ganti contoh dengan gateway HTTPS yang mendukung API v2, CORS untuk origin situs dan preflight POST JSON. Sajikan site di root HTTPS khusus dan terapkan aturan _headers pada server. Pastikan outbox kosong sebelum mengganti gateway pertama karena penyimpanan lokal terpisah per gateway utama. Instalasi awal memerlukan akses ke situs. Cache browser bisa dihapus.

Paket mandiri mematikan telemetri secara default. Setiap origin yang ditambahkan lewat --telemetry menerima alamat publik dan laporan perangkat saat pelaporan aktif. Gateway dan relay dapat melihat IP. Pilihan beberapa domain tidak menjamin operator independen. Batas sesi menghitung payload API mining dan pembacaan checkpoint, di luar aset aplikasi, overhead jaringan, monitor dan telemetri. Web Locks dan Battery API bergantung pada browser.

### Audit WebRTC eksperimental

Tambahkan `--rtc-audit` saat membuat paket mandiri untuk mengaktifkan API konsol selama sesi mining di layar aktif. Versi standar tidak membuka koneksi. Jalankan hanya antarperangkat milik sendiri melalui kanal privat terautentikasi. SDP bisa mengungkap alamat jaringan. Jangan memublikasikan SDP atau memasukkan SDP dari pihak asing. Tanpa STUN/TURN, koneksi mungkin gagal antarjaringan atau bila UDP dibatasi.

1. Setelah menerima blok baru dari relay, perangkat A menjalankan `await maxsaveAudit.offer()`. Kirim hasil teks ke B.
2. B menjalankan `await maxsaveAudit.answer(offer)` dengan variabel string berisi teks dari A. Kirim hasilnya ke A.
3. A menjalankan `await maxsaveAudit.finish(answer)` dengan string jawaban B. Selesaikan dalam 90 detik.
4. Lihat `maxsaveAudit.status()` pada B setelah satu putaran mining. Gunakan `maxsaveAudit.cancel()` untuk membatalkan koneksi. Stop mining menutup koneksi.

Untuk memeriksa rangkaian, A dapat memakai `await maxsaveAudit.offer(2)`
atau hingga 8 blok publik terakhir dari relay. Kedua perangkat harus memakai
paket baru untuk mode ini. B memvalidasi berurutan pada salinan yang sama.
Induk blok pertama harus tersedia. Jika rangkaian terputus, seluruh audit
gagal. Anggaran data berlaku untuk semua blok. Hasil count menunjukkan
jumlah blok yang diperiksa. Ini tidak menyinkronkan chain aktif.

Status sent hanya menandai penerimaan byte. Hasil id, height dan known berasal dari pemeriksaan lokal di salinan chain. Blok yang sudah dikenal menggunakan validasi sebelumnya. Status unverified juga bisa berarti induk belum tersedia. Pengujian ini tidak menetapkan tip jaringan atau independensi peer. Tidak ada perubahan cursor, saldo, outbox atau checkpoint dari jalur ini.

### Pengukuran startup dan pemulihan desktop (#20, #23, #34, #61, #63–65)

Tambahkan `--mesh-metrics` pada perintah `scripts/mesh_miner.py` dengan
peer independen yang sudah dikonfigurasi. Mesin membutuhkan ZIP resmi
terverifikasi dan alamat awal yang dapat dijangkau. Tidak ada perubahan
aturan pemilihan rantai. Hanya baris `[mesh]` yang berupa JSON agregat
tanpa alamat atau identitas. Log lain bisa memuat alamat peer.

- `first_batch_s` dihitung sejak masuk launcher hingga batch pertama yang
  selesai dengan jumlah percobaan positif. `within_60s` membandingkannya
  dengan 60 detik. Ini mencakup persiapan engine, tetapi tidak termasuk
  pengunduhan paket sebelum peluncuran. Catat startup gagal atau tanpa
  batch sebagai percobaan tidak selesai. Pisahkan jurnal kosong dan resume.
- `first_alignment_s` menandai observasi limited atau diverse pertama.
  `recovery_s` mengukur waktu dari observasi pertama isolated, stalled
  atau fork setelah keselarasan hingga kembali limited atau diverse.
  Resolusi dipengaruhi interval polling. Limited masih bisa satu jalur.
  Kedua waktu ini tidak menyatakan audit historis telah selesai.
- Pada perubahan status atau hitungan, `verified` menghitung tip peer utama
  tercatat, `matching` yang sama dengan tip lokal, `unknown` yang cocok tanpa
  kelompok, `groups` kelompok unik yang cocok dan diketahui, `asn_groups`
  bagian yang dipetakan melalui ASN lokal. Subnet berbeda bisa dimiliki
  satu operator. Periksa operator dan asal data ASN secara terpisah.

Untuk penerimaan lapangan, catat versi paket, perangkat, jaringan, jumlah
blok tertinggal, waktu batch pertama dan progres audit sampai selesai.
Bandingkan dua operator fisik tanpa akses ke layanan resmi. Periksa tip
dan kerja kumulatif setelah pemulihan. Ukur pemakaian data per miner
terpisah dari simulasi inventory #69. Hasil simulasi tidak menjamin
kapasitas relay gratis. Lihat juga [operasi arsip](ARCHIVE_OPERATIONS.md)
dan [integrasi Exchange Kit](../research/exchange/SDK.md).

### Uji startup dari jurnal kosong (#61)

Di Linux atau macOS x86-64, sediakan ZIP engine resmi yang cocok dengan
manifest. Dari akar repo, jalankan di luar wallet produksi dengan dependensi
requirements-online.txt. Ganti ZIP dengan path lokal yang sesuai.

```sh
python -B scripts/verify_mesh_startup.py --archive ZIP --light
python -B scripts/verify_mesh_startup.py --archive ZIP
```

Setiap perintah memakai home sementara, satu peer loopback berisi snapshot
rilis, dan alamat acak sekali pakai. Jalankan bergantian. Mode standar
membutuhkan beberapa GiB RAM. Batas tunggu batch default 240 detik.
Hanya proses miner uji yang dihentikan setelah batch pertama teramati.

Timer launcher dimulai setelah penyiapan peer serta ZIP lokal. Uji meminta
keselarasan dengan peer dan pesan awal audit historis pada tinggi snapshot
sebelum batch pertama. Tanpa keduanya proses gagal. Bandingkan
`within_60s` secara terpisah dari status keluar. Audit yang baru dimulai
belum menjamin seluruh riwayat valid. Uji ini tidak menilai distribusi
installer, jaringan WAN, sesi operator lain atau waktu audit sampai selesai.

### Bukti lanjutan untuk 26 butir

Kelompok berikut mencakup butir Parsial, Uji dan Kajian. Kode tersedia
juga belum berarti siap produksi.

| Butir | Bukti atau pekerjaan yang masih diperlukan |
|---|---|
| 9, 60, 61 | Bootstrap dua mesin dengan operator terpisah, tanpa iMac resmi, Cloudflare atau GitHub. Catat waktu startup, sumber seed, dan hasil audit penuh. |
| 62, 63, 65 | Ukur pemulihan koneksi dan keselarasan setelah partisi pada jaringan uji terpisah. Bedakan operator dari kelompok subnet. |
| 42, 66, 67 | Pemutusan daya pada media uji dan interupsi setiap penulis data. Retensi dan salinan sudah diperiksa pada simulasi. |
| 44 | Kajian state commitment terpisah sesuai PEER_RESILIENCE.md. Tidak ada perubahan konsensus. |
| 45–49 | Evaluasi sinkronisasi WebRTC, persistensi direktori gateway, keragaman operator, cache dan resume di perangkat nyata. |
| 50–52 | Ukur baterai, trafik dan operasi paket mandiri lintas dua origin komunitas. Uji penangguhan tab jika cakupan perangkat membutuhkannya. |
| 53, 57–59 | Uji agregasi lokal lintas operator, kualitas data, privasi dan monitor mandiri. Pisahkan laporan H/s dari kerja terverifikasi. |
| 68–69 | Ukur trafik startup dan sinkronisasi penuh per miner serta biaya layanan gratis. |

Pengukuran lokal Linux x86-64, satu thread, basis 866dc79, tinggi 3.240
dan 3.386 frame. Satu pengulangan per mode dengan pemeriksaan tanda audit.

| Mode | Tip selaras | Batch pertama selesai | Audit mulai | ≤60 detik |
|---|---:|---:|---|---|
| Ringan | 49,493 dtk | 54,446 dtk | Ya | Ya |
| Standar | 48,209 dtk | 102,192 dtk | Ya | Tidak |

Sebagian pengukuran berbagi CPU dengan tes lain. Jangan mengekstrapolasi
hasil ke perangkat pengguna. Ukur keduanya lagi di perangkat target dengan
beban terkendali. Mode ringan tersedia lewat `--light` dan tetap opsional.

### Uji transfer awalan rilis (#36, #61)

Pengulangan dengan [petunjuk awalan](P0_MESH.md) pada Linux x86-64,
satu thread dan satu peer loopback, checkpoint 3.240 dengan 3.386 frame.
Perintah sama dengan uji startup di atas. Setiap proses memakai jurnal
baru. Baris pembanding menggunakan kode fe81b04 dengan penghitung payload
yang sama. Hasil historis mode standar sebelum perubahan ada di atas.

| Mode | Tip selaras (detik) | Batch pertama (detik) | Payload peer (byte) |
|---|---:|---:|---:|
| Ringan, sebelum | 45,829 | 49,914 | 1.475.289 |
| Ringan, sesudah | 0,885 / 0,983 | 5,361 / 5,364 | 2.065 / 2.673 |
| Standar, sesudah | 1,089 / 0,861 | 52,303 / 53,004 | 2.673 / 2.673 |

`peer_payload_bytes` menghitung byte yang dibebankan ke anggaran listener
selama percobaan hingga penghentian miner. Permintaan lain bisa ikut
terhitung. Header HTTP, TLS, unduhan installer dan snapshot yang sudah
tersedia lokal berada di luar pengukuran. Ini belum mengukur penggunaan
layanan publik, startup dengan banyak peer, atau durasi audit penuh.

### Batas monitor mandiri (57–59)

Urutan konfigurasi paket penting. Gateway pertama menerima pencarian riwayat
wallet. Relay telemetri pertama menerima pencarian perangkat dan riwayat
identitas. Jika layanan tersebut mati, pencarian bisa gagal tanpa diteruskan
ke operator kedua. Pengiriman laporan opt-in tetap menuju semua relay
telemetri yang dikonfigurasi. Operator dapat melihat IP pemohon.

Statistik jaringan umum dapat beralih setelah timeout, respons rusak, atau
validasi jaringan gagal. Dengan beberapa gateway, monitor tidak meneruskan
ETag antaroperator. Laporan perangkat dipilih per halaman setelah pemeriksaan
tanda tangan, wallet, dan umur. Identitas yang sudah ditampilkan tidak
dihitung lagi pada halaman berikutnya. Ini tidak mengukur daya komputasi
secara independen atau menjamin satu identitas per perangkat fisik.

### Penggabungan telemetri lokal

Dengan Node 22+, gunakan satu hingga empat berkas JSON respons snapshot
untuk wallet yang sama (maksimal 20 laporan dan 256 KiB per halaman).
Simpan berkas secara privat karena memuat alamat dan identitas publik.

```sh
node scripts/combine_telemetry.mjs relay-a.json relay-b.json
```

Alat ini tidak mengirim permintaan jaringan. Ia mengabaikan total dari
relay, memeriksa tanda tangan, batas waktu dan wallet, lalu menghitung
laporan terbaru per identitas di seluruh berkas. Konflik pada waktu terbaru
dikeluarkan. Hasil hanya mencakup sampel yang dimasukkan. Nilai
`more_pages_advertised` menunjukkan setidaknya satu halaman memiliki cursor
lanjutan. Angka bukan pengukuran independen H/s atau jumlah perangkat fisik.

Gateway HTTPS paket mandiri memeriksa urutan halaman sebelum replay.
Jika format atau urutan salah, gateway berikutnya memulai pemeriksaan
jaringan dan pemulihan cursor sendiri. Ini tidak menggantikan validasi blok.

### Restart saat menyimpan checkpoint mesh (#42, #67)

Jalankan `python -B -m unittest discover -s tests -p test_mesh_release_crash.py`.
Uji memakai checkpoint rilis yang diperiksa terhadap pin, respons peer
terkompresi dalam memori dan direktori sementara. Proses berhenti paksa
tepat sebelum atau setelah penggantian file cache. Sebelum penggantian,
cache usang tetap utuh dan proses baru harus mengambil ulang checkpoint.
Sesudah penggantian, proses baru dapat membaca checkpoint tanpa membuka
sesi peer. Uji ini tidak mengukur ketahanan terhadap kehilangan daya fisik
atau menjamin pembersihan file sementara setelah proses mati.

### Ukuran berkas setelah pemangkasan (#40)

Untuk inspeksi offline gunakan `python -B scripts/prune_miner.py --root DIREKTORI --report`.
Tanpa `--apply`, jumlah baris menunjukkan kandidat saja. `before_bytes`
dan `total_bytes` menjumlahkan panjang berkas jurnal, cache dan berkas
pendamping SQLite sebelum dan sesudah operasi. `change_bytes` adalah
selisih akhir dikurangi awal. Nilai negatif berarti ukuran berkas mengecil.
Perubahan WAL juga dapat memengaruhi hasil. Alokasi fisik disk dapat berbeda.

`reusable_bytes` menunjukkan ukuran halaman kosong yang sudah tersedia
di masing-masing database saat diperiksa. SQLite bisa memakai kembali
halaman itu meski ukuran berkas tetap. Saat status `busy`, ketiga metrik
baru bernilai null. Pemadatan tetap manual dan terpisah dari mode terjadwal.

Uji `test_storage_maintenance.py` pada database sementara di Linux
menghapus 1.003 entri kedaluwarsa dari masing-masing tabel. Ukuran tetap
1.040.384 byte dengan 122.880 byte halaman kosong. Setelah pemadatan
ukurannya 901.120 byte. Hasil bergantung pada isi dan konfigurasi SQLite.

# MAXSAVE · riwayat trial dan cara membaca jaringan

Baseline [e02c5b5](https://github.com/maxtradeadv/MAXSAVE/tree/e02c5b5), 23 Desember 2026 WIB. [Indeks 272 PR](PR_HISTORY_273.md) · [Roadmap 70 butir](NETWORK_ROADMAP.md) · [Prosedur lapangan](MESH_FIELD.md) · [Tracker lama](../MASTER-TRACKER.md).

## Sebelum meminta waktu operator

1. Cari skenario di bawah dan baca PR terkait, termasuk komentar penutup. Bedakan PR, nomor roadmap dan issue. Periksa perubahan sejak bukti terakhir pada jalur yang sama. Kode lama yang ditutup bisa masuk melalui PR gabungan.
2. Cocokkan peran pengirim dan penerima, profil jaringan, kondisi jurnal awal, sumber peer, gangguan dan hasil yang diukur. Gunakan bukti lama bila pertanyaannya sudah terjawab. Data yang belum ditemukan tetap berstatus belum diketahui.
3. Jika ada celah, periksa log tersimpan atau jalankan uji lokal dahulu. Sebelum trial fisik, tulis bukti lama, satu pertanyaan baru, kriteria lulus dan cara memulihkan kondisi awal. Jangan hapus jurnal, menggandakan penulis wallet, membuka Funnel atau mematikan layanan produksi untuk membuat skenario uji.
4. Tambahkan hasil unik di sini dengan tanggal, commit, peran, kondisi awal, ukuran, batas kesimpulan dan referensi. Gabungkan salinan log yang sama. Hilangkan alamat wallet, IP, nama host, akun, lokasi privat dan rahasia.

## Apa yang sudah terbukti

| Bukti | Hasil yang bisa dipakai kembali | Batas |
|---|---|---|
| [PR #275](https://github.com/maxtradeadv/MAXSAVE/pull/275), 23 Desember 2026, [CI 492195c](https://github.com/maxtradeadv/MAXSAVE/actions/runs/51259440858) | Paket mandiri Chromium dengan WASM RandomX asli, dua gateway HTTPS loopback dan jurnal kosong. Setelah status valid, A mengembalikan 410 saat membaca blok. B melayani dari cursor 0. Sesudah reload, B dipilih lebih dahulu dan gagal 410, lalu A melayani dari 0. Dua sesi menghasilkan hash saat online tanpa permintaan browser ke origin luar. | Service worker dinonaktifkan, sertifikat lokal uji, satu mesin. Belum mengukur startup chain aktif, penerimaan blok, independensi operator, Safari atau target 60 detik. Trial baru perlu menambah bukti tersebut. |
| PR #50 · [preview](PUBLIC_PREVIEW.md) | Dua Mac pada Wi-Fi membaca output yang sama di blok 16. MacBook memvalidasi transfer testnet lintas jaringan melalui Tailscale di blok 5. | Dua profil awal yang berbeda. |
| [Migrasi P2P](../P2P-MIGRATION.md) dan [PR #103](https://github.com/maxtradeadv/MAXSAVE/pull/103) | MacBook lulus loopback enam blok. Dalam uji fisik lewat reverse SSH dan Tailscale, MacBook menambang blok keenam selama iMac mati sebagai penerima. Setelah iMac kembali, blok diterima, pembayaran bertanda tangan dan bootstrap ulang lulus tanpa Cloudflare. | Pengiriman tertunda ke penerima semula. Belum mengukur perpindahan ke peer lain saat gangguan. |
| PR #114, #124, #156 | Ada bukti lokal untuk restart offline, antrean keluar dan respons gagal. #124 melaporkan hash terus bertambah saat 503 atau timeout. | #124 mencatat uji fisik sebagai rencana. #156 masih meminta konfirmasi pada Windows. |
| [PR #137](https://github.com/maxtradeadv/MAXSAVE/pull/137) dan [riset wallet](../research/wallet-security/README.md) | HTTPS staging dua Mac sampai blok 17 dan Safari pada jurnal yang sama. Panduan juga mencatat peran penerima di MacBook. | Staging wallet. |
| [PR #141](https://github.com/maxtradeadv/MAXSAVE/pull/141) | iMac dan MacBook memverifikasi 818 frame sampai blok 807. Kedua miner mengikuti jaringan Online dan blok 812 dari iMac diterima. | PR menyebut kedua perangkat saat itu tidak menjalankan daemon peer terpisah. |
| PR #157, #198, #237–239, #244, #256 | Discovery, pemulihan Funnel, replikasi, pengujian transfer terputus dan pemulihan cabang. Lihat [relay](COMMUNITY_RELAYS.md), [uji pemulihan](OFFLINE_RECOVERY.md) dan [tes partisi](../tests/test_mesh_resilience.py). | Pisahkan simulasi, dua proses lokal, dua jaringan fisik dan dua operator. |
| PR #267–270 · [catatan mesh](MESH_FIELD.md) | MacBook ke iMac dengan jurnal lama mencapai batch pertama 291,669 detik. Reproduksi Linux dari height 3090 dan cursor 64 mencapai 3278, batch pertama sekitar 14 detik. | Kondisi awal berbeda. Tidak ada perbandingan sebelum dan sesudah pada MacBook dengan beban identik. |

### Log lapangan operator, 22–23 Desember 2026

Ringkasan percakapan dan log operator. PR menunjukkan versi fitur. Log lapangan berikut tidak seluruhnya tersimpan di GitHub.

| Sesi | Bukti yang sudah ada | Yang belum bisa disimpulkan |
|---|---|---|
| Windows, trial setelah #270 | Checkpoint lokal sequence 3425, height 3279. Selaras 6,403 detik, batch pertama 15,346 detik. Audit berjalan dari 202. | Pengguna lama. Uji instalasi baru #61 masih berbeda. |
| Windows semalaman | Blok 3292–3294 muncul berurutan pada backup. Saat pemeriksaan berikutnya outbox kosong, cursor iMac 3445, receipt audit 3240 dan tidak ada marker mismatch. | Receipt pada batas 60 blok. Tidak mengesahkan semua height sesudahnya. Status stalled bisa terjadi karena tip lama walau peer masih cocok. |
| #271–273 · monitor | Windows dan MacBook muncul bersama pada satu wallet. Dua perangkat dan 2,573 H/s cocok antara snapshot dan perhitungan cloud saat pengamatan pasca pembaruan bridge. MacBook dan Windows juga berhasil membaca laporan bertanda tangan pada waktu berbeda. | Perangkat aktif berarti laporan baru dalam 76 menit. Dua perangkat tidak berarti dua operator. |
| iMac · bridge | Operator mengubah perhitungan umur laporan dari waktu snapshot ke waktu sekarang dan 120 ke 76 menit pada salinan layanan lama. Checksum patch cocok, listener hidup, respons lokal tanpa autentikasi 401 dan backup mengembalikan height 3307. | Kode layanan hanya mendapat patch terbatas. Update checkout tidak otomatis memperbarui layanan. Jangan ulangi instalasi atau restart hanya untuk mengecek port. |
| #273 · MacBook sebagai relay blok | Daemon privat dengan jurnal terpisah mengambil blok dari iMac. Height 80 lalu 288, checkpoint 240. Windows mendapat HTTP 200 dari MacBook via Serve privat dalam 10,815 detik, ping langsung 32 ms. | Jalur terbukti. Satu sampel ketika sinkronisasi belum cukup untuk menentukan penyebab latensi. Belum ada bukti tip akhir atau perpindahan otomatis Windows. |
| #273 · kapasitas | Windows lulus 23 tes telemetri. Dua layanan loopback menguji deduplikasi dan kegagalan satu relay. Model 100 ribu di MacBook cocok dengan Linux. Model sejuta di 128 relay mencapai 17.318 identitas maksimum dan 1.664.976 permintaan per hari pada relay tersibuk. | Simulasi deterministik. Jangan ulang skenario yang sama untuk mengklaim kapasitas WAN atau biaya gratis. |
| Mobile | Sesi Safari MacBook harus dibedakan dari iPhone 12 yang dilaporkan berhenti saat layar mati. | Belum ada pengukuran konsumsi baterai atau bukti mining iOS saat terkunci. |

## Peta mekanisme pada baseline

- **Rantai Online.** [Aturan](../engine-v2/pow_chain_candidate.py) dan [emisi](../maxsave/annual_emission.py) memakai interval acuan 60 detik, satuan atom, horizon 99 tahun dan batas 99 juta MSV. Parameter eksperimen awal berbeda. [Wallet Online](../maxsave/online-wallet-upgrade.mjs) menetapkan aktivasi transaksi versi baru pada height 1000. Pertahankan engine bertanda tangan, aturan konsensus serta tampilan yang sudah disepakati.
- **Miner dan wallet.** [Launcher Online](../maxsave/online.py) dan [launcher mesh](../scripts/profile_miner.py) memilih jalur berbeda. Online dapat memakai Coin, backup dan discovery. Mesh memakai peer yang dikonfigurasi, seed atau opsi LAN. Gossip perlu opsi tersendiri. Jangan menganggap penggunaan URL eksplisit sebagai penemuan otomatis. Penguncian penulis berlaku per direktori. Gunakan data terpisah untuk daemon.
- **Sinkronisasi.** [PeerClient](../engine-v2/peer_v2.py) memvalidasi blok secara lokal. Cabang aktif mengikuti aturan kerja. [Checkpoint 3240](MINING_CHECKPOINT.md) berada pada urutan 3383 di Coin dan 3386 di backup. Jangan salin cursor antarrelay. [Mesh desktop](../scripts/desktop_mesh.py) dengan pemulihan rilis dapat memvalidasi ujung cabang sambil melanjutkan jurnal. [Audit](../engine-v2/history_audit.py) memeriksa riwayat terpisah. Bedakan waktu sampai batch, audit mulai, kecocokan state dan pengiriman blok.
- **Relay.** [Daemon](../engine-v2/peer_daemon.py) dapat melayani loopback privat. Tailscale Serve membatasi akses ke tailnet. Funnel adalah publik. Endpoint backup melalui [Worker](../research/mobile-miner/mobile-relay.mjs) bisa mengarah ke bridge iMac. Dua URL dapat berbagi satu sumber. [Status mesh](../scripts/mesh_health.py) menghitung kelompok jalur. Bahkan diverse tidak membuktikan operator independen atau ketahanan Sybil dan Eclipse.
- **Mobile dan monitor.** [Miner browser](../research/mobile-miner/online-miner.mjs) memiliki cache dan gateway sendiri. [Telemetri desktop](../research/mobile-miner/public_telemetry_runtime.py) pada mesh bersifat opt-in. Laporan per jam, riwayat 72 jam, status aktif 76 menit. Tanda tangan membuktikan sumber laporan. H/s tetap dilaporkan sendiri. Relay telemetri tidak otomatis melayani blok. Kegagalan monitor tidak menentukan validitas mining.
- **Integrasi pihak ketiga.** [Exchange Kit](../research/exchange/SDK.md) membedakan HTTP sandbox publik, pembukuan lokal dan pengiriman lewat peer operator. Jangan menyamakan uji kontrak dengan penyelesaian dana nyata. Tidak perlu menjalankan transaksi untuk menguji failover.

## Keputusan untuk trial berikutnya

[Roadmap](NETWORK_ROADMAP.md) masih memuat 44 kode, 16 parsial, 9 uji dan 1 kajian. Angka ini menunjukkan jenis bukti. Nomor di bawah adalah nomor roadmap.

- **#62**. Pertanyaan baru adalah apakah miner Windows yang sama dapat menerima dan memvalidasi blok baru melalui B ketika akses langsungnya ke A terganggu. Pakai hanya jika A dan B sudah selaras. Batasi gangguan ke klien uji. Catat perubahan sumber, ID blok baru, waktu pulih, hash yang terus bertambah dan hasil setelah A kembali. Respons status saja belum cukup. Jika B masih mengambil data dari A, kesimpulannya hanya failover jalur klien.
- **#9, #60, #61**. Pisahkan uji pertama kali dari resume. Inventarisasi paket dan seed lokal, matikan telemetri opsional pada klien uji dan ukur batch serta hasil audit. MacBook yang hanya memakai iMac sebagai upstream belum membuktikan kemandirian penuh. Jangan mengosongkan wallet lama.
- **#63, #65**. Dua koneksi dalam satu tailnet belum membuktikan dua operator. Prioritaskan bukti operator berbeda dan pemulihan partisi pada jaringan uji terisolasi. Tidak perlu memutus layanan pengguna.
- **#53, #59, #68–70**. Gunakan sampel lintas operator, biaya aktual, trafik dan pertumbuhan disk 7 serta 30 hari bila tersedia. Jangan meminta tes ping atau simulasi identik untuk menutup butir ini.

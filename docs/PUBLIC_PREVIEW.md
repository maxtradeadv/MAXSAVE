# Pratinjau publik MAXSAVE Online

MAXSAVE Online memakai RandomX v2 dan genesis Online yang sama di desktop, Mobile Miner, dan Monitor. Gunakan branch `main` serta Python 3.12 atau lebih baru untuk Wallet Online dan miner terminal. Buka [panduan Coin](https://coin.maxsave.workers.dev/), [Mining Mobile](https://mobile.maxsave.workers.dev/), atau [Monitor Mining](https://mobile.maxsave.workers.dev/monitor/).

Wallet Online menyimpan kunci di komputer dan mengirim transaksi yang sudah ditandatangani. Miner memasukkan transfer dari antrean ke blok. Mobile Miner memakai alamat publik hex 64 karakter. Monitor membaca dan memverifikasi arsip untuk menampilkan blok dan reward kumulatif, termasuk dari snapshot lokal saat relay tidak tersedia. [Status dan bukti terkini](../MASTER-TRACKER.md)

## Riwayat pengujian profil lokal dan testnet

Catatan berikut memakai [profil dan panduan testnet lama](FIRST_MINING.md), yang memiliki genesis serta penyimpanan terpisah dari MAXSAVE Online.

## Bukti uji per 22 November 2026

| Skenario | Hasil |
| --- | --- |
| Transfer pada Wi-Fi yang sama | iMac dan MacBook membaca output 0,60 MSV yang sama pada blok 16 di profil lokal. |
| Transfer lintas jaringan lewat Tailscale | MacBook memvalidasi output 0,01 MSV pada blok 5 di profil testnet. Hash bloknya `0bc5e2160114a166f5247a08494bea40f50956771ba22bbea70ddb67272bc58a`. |
| Sambung ulang lewat Tailscale | Operator melaporkan kedua Mac kembali sinkron hingga tinggi 7. Bukti output 0,03 MSV setelah pemulihan masih belum dicatat. |

Ulangi pengujian lokal dengan `./scripts/check-local-testnet.sh` setelah
menginstal dependensi. Catat versi sistem operasi, Python, commit, tinggi
blok sebelum dan sesudah percobaan, serta hash blok saat melaporkan hasil.
Simpan kata sandi dan file `wallet.pem` di perangkat masing-masing.

## Pembaruan bukti uji per 23 November 2026

| Skenario | Hasil dan status |
| --- | --- |
| Discovery di Mac, sekitar 21 ribu blok | Operator melaporkan miner berjalan hingga tinggi 21.098 dan kemudian keluar ketika SQLite terkunci. Transfer juga dilaporkan sudah punya hash saat saldo penerima belum berubah. Database Mac belum diuji ulang dari lingkungan cloud. |
| Dua wallet Discovery di Linux | Bukti transfer tersedia di pengirim. Ekspor dan impor blok tervalidasi membuat bukti dan saldo dapat dibaca di database penerima. |
| Reconnect signed di Linux | 175 blok, 172 transfer, dan tiga kali restart. Setiap restart menyusul 25 blok. Sinkronisasi ulang langsung mengirim nol blok. |
| SQLite dan reorg di Linux | Uji mencatat transfer sekali setelah lock dilepas. ID permintaan tetap dikenali setelah restart. Bukti yang keluar dari rantai aktif ditandai terpisah. |

Lihat [metode dan hasil benchmark](TESTNET_RECONNECT_BENCHMARK.md) dan
[prosedur staging PWA di Cloudflare](CLOUDFLARE_PREVIEW.md).

## Rencana historis sebelum MAXSAVE Online tersedia

Pada tahap ini prototipe mengirim blok ke peer yang dikonfigurasi melalui VPN privat. Rencana di bawah mencatat sasaran pengujian saat itu:

- Tetapkan profil testnet publik dan prosedur reset agar peserta dapat
  mengenali genesis serta versi yang benar.
- Siapkan bootstrap peer, pembatasan sumber daya per koneksi, dan
  pemantauan node. Uji sinkronisasi dari nol, putus-sambung, serta pemulihan
  saat salah satu node bootstrap tidak aktif.
- Uji persaingan cabang dan konsistensi saldo pada beberapa operator
  independen. Catat bukti replay dan batas beban sebelum mengumumkan
  endpoint publik.

Gunakan [cakupan keamanan](SECURITY_SCOPE.md) untuk menilai hasil.
Testnet memakai pekerjaan SHA-256d dengan target tetap dan tier reward
yang dipilih pemanggil. Keamanan produksi, keadilan reward, ketahanan
terhadap ASIC, dan target distribusi 99 tahun masih memerlukan validasi.

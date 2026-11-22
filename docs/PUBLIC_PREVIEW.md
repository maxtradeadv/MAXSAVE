# Pratinjau publik MAXSAVE

MAXSAVE dapat dicoba sebagai prototipe untuk menambang dan mengirim MSV
uji. Mulai dari [panduan wallet dan mining](FIRST_MINING.md). Profil
`testnet` memakai genesis dan penyimpanan sendiri. MSV uji hanya berlaku
di rantai uji tersebut dan tidak mewakili dana nyata.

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

## Sebelum membuka node ke internet

Prototipe saat ini mengirim blok ke peer yang dikonfigurasi melalui VPN
privat. Uji Tailscale mengukur jalur privat tersebut. Untuk membuka testnet
kepada peserta internet, pekerjaan berikut masih terbuka:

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

# Trial mobile dengan dua operator relay

Gunakan dua gateway HTTPS dari operator yang berbeda dan origin HTTPS
khusus untuk paket mobile. Minta izin kedua operator untuk akses trial
dan jadwalkan gangguan hanya pada gateway staging A. Gunakan jaringan
yang berbeda untuk perangkat mobile dan relay. Satu sesi dapat mengukur
startup, perpindahan relay, resume, trafik dan pembacaan monitor.

## Pemeriksaan sebelum sesi

- Catat operator, fungsi tiap origin, dan waktu UTC. Konfirmasi bahwa
  kedua origin adalah gateway yang dikelola operator tersebut.
- Gateway menyediakan `/api/v2/status`, `/api/v2/blocks`, dan
  `/api/v2/mempool`. Periksa genesis, tinggi dan tip, serta akses satu
  blok sesuai panduan [relay komunitas](COMMUNITY_RELAYS.md).
- Untuk setiap gateway, respons GET harus mengizinkan origin PWA melalui
  `Access-Control-Allow-Origin`. OPTIONS untuk JSON POST harus memberi
  respons 2xx, mengizinkan metode POST, header content-type dan origin
  yang sama. Contoh pemeriksaan dari jaringan klien memakai variabel
  `SITE`, `GATEWAY_A` dan `GATEWAY_B` yang berisi origin HTTPS.

```sh
for gateway in "$GATEWAY_A" "$GATEWAY_B"; do
  curl -fsS --max-time 15 -D - -H "Origin: $SITE" "$gateway/api/v2/status"
  curl -fsS --max-time 15 -D - -o /dev/null -X OPTIONS \
    -H "Origin: $SITE" -H 'Access-Control-Request-Method: POST' \
    -H 'Access-Control-Request-Headers: content-type' "$gateway/api/v2/blocks"
done
```

Buat paket dengan [package-mesh.py](../research/mobile-miner/package-mesh.py)
dan artefak build tepercaya. Beri satu label `--operator` per
`--gateway` dan tambahkan `--telemetry` untuk origin yang melayani
snapshot publik. Publikasikan paket pada origin trial yang memakai
aturan `_headers` dari hasil build. Arahkan browser perangkat ke origin itu.

## Satu sesi, tiga pengukuran

1. Pada browser mobile, gunakan profil baru dan alamat publik wallet uji.
   Catat browser, jenis jaringan, kondisi baterai, waktu ke hash pertama,
   relay awal dan tinggi terverifikasi. Simpan ringkasan sesi.
2. Biarkan hashing berjalan. Hentikan endpoint staging A dengan kesepakatan
   operator. Catat waktu gangguan dan waktu saat hashing dilaporkan
   online kembali lewat B. Periksa tinggi dan penambahan hash, lalu tutup
   dan buka kembali paket ketika A masih mati. Catat relay pertama setelah
   reload, waktu ke hash pertama dan tinggi terverifikasi. Aktifkan lagi
   endpoint A setelah trial. Jika alat ukur browser mendukung, simpan byte
   per origin untuk startup, perpindahan dan resume, serta tandai cache
   dingin atau hangat. Catatan kondisi baterai satu sesi memberi konteks
   pengujian.
3. Jalankan monitor dari jaringan klien dengan dua URL telemetri. Pakai
   label dari operator asli di langkah awal. Bila keduanya memuat laporan
   yang sama, periksa bahwa identitas dihitung sekali. Catat waktu snapshot,
   total sumber tersedia, identitas aktif dan konflik. Ringkasan otomatis
   bersifat parsial dan H/s adalah angka yang dilaporkan perangkat.

```sh
node scripts/monitor_relays.mjs --hourly-cache --operators=operator_a,operator_b \
  --min-operators=2 "$TELEMETRY_A" "$TELEMETRY_B"
```

## Pemeriksaan cloud sebelum relay kedua tersedia

Coin dan Mobile backup memberi HTTP 200 untuk status dan genesis yang sama.
Backup melaporkan tinggi 3.314, sequence 3.461 dan daftar `peers` kosong.
Coin melaporkan 3.457 blok cache. Kedua rute menjawab HTTP 405 pada OPTIONS
blok untuk origin staging baru. Monitor publik melayani satu snapshot
dengan nol identitas aktif saat pengamatan. Hasil ini menunjukkan
ketersediaan rute yang ada. Cakupannya masih satu infrastruktur dan
belum menjadi bukti trial di dua operator.

## Jalur privat MacBook dan iMac

Safari iPhone 12 membaca kedua relay dengan genesis dan tip yang sama,
tinggi 3.314 dan sequence 3.461. Daemon kedua relay menjawab status HTTP 200
tanpa header CORS dan OPTIONS HTTP 501. Untuk trial dua perangkat di
tailnet, gunakan `scripts/mobile_cors_proxy.py` pada masing-masing relay.
Adapter memakai port loopback 18450 dan hanya mengizinkan satu origin PWA.
Arahkan ke 18444 pada iMac dan 18449 pada MacBook. Gunakan port Serve
tambahan yang kosong dan pertahankan pemetaan Serve relay lama. Uji dari
Safari setelah kedua adapter mengembalikan preflight 204 dengan origin
yang sama. Matikan adapter dan rute Serve tambahannya setelah trial.


### Hasil Safari iPhone 12

Pada 27 Desember 2026, Safari membaca dua relay milik operator yang sama.
Keduanya menjawab OPTIONS dengan HTTP 204 dan mengizinkan origin trial.
Pada sesi foreground dengan jurnal aktif, Safari melaporkan tinggi 3.314
dan cursor 3.461. Pada dua sesi, API siap dalam 3,675 dan 4,830 detik.
Miner mencatat 88 dan 242 hash dengan laju aktif rata-rata 1,66 dan
2,66 H/s. Keduanya selesai tanpa retry koneksi atau error. Ringkasan
mencatat nol perpindahan relay dan belum menunjukkan ke mana setiap
permintaan diarahkan saat gangguan, sehingga failover Safari tetap terbuka.

Paket berikutnya memperlihatkan Komunitas 1 untuk gateway pertama dan
Komunitas 2 untuk gateway kedua, baik selama mining online maupun di
ringkasan sesi. Dalam launcher trial, urutan iMac lalu MacBook berarti
Komunitas 1 adalah iMac dan Komunitas 2 adalah MacBook. Saat mining online
sudah berjalan, putus hanya rute Serve :10000 milik gateway yang tampil.
Biarkan Serve :443 untuk halaman Safari tetap aktif. Salin ringkasan
saat gateway pertama masih terputus, lalu pulihkan rute trialnya.

Sesi gangguan berikutnya berlangsung 84 detik dengan API siap 8.597 ms,
158 hash, laju aktif 2,48 H/s dan tinggi terverifikasi 3.314. Ringkasan
mencatat dua kali perpindahan gateway dengan alasan terakhir `Load failed`
dan relay terakhir tersinkron `Komunitas`. Ini menunjukkan mekanisme
perpindahan aktif dan sesi dapat sinkron lewat gateway komunitas. Penghitung
bertambah saat gateway dipilih, sehingga angka dua tidak menyatakan dua
pemulihan berhasil. Ringkasan ini tidak mengikat sinkronisasi ke arah
perpindahan tertentu atau mengukur durasi pemulihan selama rute terputus.

Setelah Stop dan Start kembali, sesi iPhone berikutnya berlangsung 88 detik.
API siap dalam 4.056 ms dan miner menghasilkan 159 hash pada 2,54 H/s.
Ringkasan melaporkan satu blok ditemukan, satu pengakuan penerimaan dari
relay, tinggi terverifikasi lokal 3.315, satu retry koneksi dan satu
perpindahan dengan alasan `Load failed`. Saldo masih ditandai sementara
dan reward sesi pada chain aktif lokal tercatat nol. Bukti ini mencakup
start ulang serta penerimaan relay dari perangkat fisik dalam tailnet.
Label generik `Komunitas` belum mengidentifikasi relay dan data ini belum
memastikan blok itu disertakan pada chain yang dilihat node lain.


### Resume WebKit dalam simulasi HTTPS

CI memakai WebKit dengan viewport mobile, dua gateway loopback dan
artefak RandomX WASM. Skenario mulai di gateway A pada tinggi 3.240,
kemudian menutup tab. Saat A tidak melayani blok, tab berikutnya beralih
ke B. Setelah tab itu ditutup, tab baru pada profil yang sama memilih B
sejak awal, memeriksa batas checkpoint, dan kembali hashing. Tes
mensyaratkan replay nol frame dan kurang dari 64 KiB total isi respons
blok yang berhasil selama resume. Angka itu terbatas pada respons blok
di fixture, di luar aset web, overhead jaringan, dan konsumsi baterai.

# Bukti A, B dan C setelah PR #273

Lihat [riwayat](TRIAL_HISTORY.md) sebelum meminta uji perangkat.
Regresi lokal Linux lulus untuk 90 tes JavaScript mobile dan 46 tes Python
terpilih (storage_maintenance, journal_copy, mesh_audit_crash,
mesh_release_crash, mobile_mesh_package, monitor_distribution,
public_telemetry dan imac_telemetry). Status parsial tetap terbuka.

## A · #40, #42, #66, #67, #70

Contoh untuk direktori tujuan baru pada volume yang mendukung hard link.

```sh
python3 -B scripts/journal_copy.py ~/.maxsave-online/v2.sqlite3 ./backup-01
python3 -B scripts/journal_copy.py ./backup-01/snapshot.sqlite3 ./replay-01 \
  --restore-sha256 "$DIGEST" --verify-native ./maxsave-rx-light --expect-tip "$TIP"
```

Simpan nilai sha256 dari keluaran pertama secara terpisah dan gunakan sebagai
DIGEST. Isi TIP dengan ID blok lengkap dari jurnal terverifikasi pada saat
backup. Ambil nilai tersebut dari posisi snapshot yang sama saat memeriksa
jurnal yang masih bertambah. Gunakan engine lokal yang sudah diverifikasi
dan salinan sendiri yang tepercaya. Lindungi direktori
dengan izin sistem berkas privat. SQLite backup mencakup WAL yang sudah
commit. Pemeriksaan integritas, urutan dan referensi outbox dilakukan sebelum
publikasi. Salinan tidak mencakup kunci, guard, checkpoint atau basis audit.
Opsi `--verify-native` menjalankan replay terisolasi seluruh jurnal sebelum
publikasi dan dapat memakan waktu. Keluaran mencantumkan tinggi dan tip hasil
replay. Opsi `--expect-tip` mewajibkan tip yang cocok. Periksa guard sebelum
memakai salinan untuk pemulihan.
Jangan menimpa direktori aktif atau mengirim ulang outbox dari salinan.
Sesudah interupsi gunakan tujuan baru. Uji penghentian proses sebelum
publikasi tidak membuktikan ketahanan pada listrik padam. Masih perlu
cakupan semua penulis dan sampel 7/30 hari dengan jeda serta status busy.

## B · #45–52

Untuk package-mesh.py tambahkan satu --operator per --gateway menurut
urutan, misalnya --operator tim_a --operator tim_a --operator tim_b.
Label lokal membantu memilih jalur cadangan. Label tidak membuktikan
independensi. Uji paket menggunakan dua origin simulasi tanpa layanan pusat.
Uji lain mencakup 410 setelah handshake, reset cursor, penghentian tab lama,
pembatalan validasi dan cabang samping pada delapan frame terakhir.
Pemeriksaan RTC tetap terpisah dari chain aktif. Ukur penggunaan data
dan baterai, perpindahan gateway saat resume serta RTC antarperangkat
di paket mandiri sebelum menutup butir ini.

## C · #53, #57–59

```sh
node scripts/monitor_relays.mjs --hourly-cache https://mobile.maxsave.workers.dev/telemetry/v1
node scripts/monitor_relays.mjs --operators=tim_a,tim_b --min-operators=2 --max-milli-hs=100000 "$BASE_A" "$BASE_B"
```

BASE_A dan BASE_B adalah URL HTTPS yang berakhir /telemetry/v1.
CLI hanya mengambil halaman publik pertama, maksimal 20 laporan per URL.
Tidak mengirim kueri wallet atau identitas. Operator tetap melihat IP.
Batas contoh hanya untuk penyaringan lokal. Angka mentah tetap tersedia.
Salinan laporan terbaru dari label sama dihitung sekali. Kesepakatan
salinan tidak membuktikan laju hash atau ketahanan Sybil.
Default toleransi waktu snapshot 300 detik. --hourly-cache juga menerima
snapshot yang lebih lama dalam jam UTC berjalan sesuai cache bridge,
ditandai cachedOverFiveMinutes. Batas aktif 76 menit memakai waktu laporan.
Uji baca satu sumber publik menemukan 3 identitas, 2 aktif, 2735 mH/s aktif,
tanpa konflik. Belum membuktikan cakupan seluruh jaringan, privasi IP
atau operasi mandiri lewat operator independen.

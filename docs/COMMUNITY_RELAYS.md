# MAXSAVE community relays

Desktop starts with Coin and the iMac backup. It prepares community endpoints in
the background from the GitHub directory and its Mobile mirror. A warmed client
can also use recently verified addresses when both directories are unreachable.
A brand-new client needs at least one reachable directory or an explicit peer
URL. The directory is an address list, and every node validates blocks locally.
An explicit `--peer`, `--peer-seeds` or local `peer-seeds-v2.json` retains the
operator's chosen connections.

## Run a community relay

Install Tailscale and connect it to an account with Funnel enabled. Verify or
install the usual MAXSAVE engine from the checkout first.

```bash
.venv/bin/python -c 'from maxsave.online_wallet import ensure_native; ensure_native()'
.venv/bin/python engine-v2/peer_daemon.py --native ./maxsave-rx-light --data-dir ./community-relay-data --port 18445 --publish-funnel
```

On Windows use `.\.venv\Scripts\python.exe` and `.\maxsave-rx-light.exe` in
place of the Python and engine paths. The daemon opens its native API on
loopback. The foreground Funnel exposes only that API and closes when the
daemon stops. The default public port is 8443. Choose `--funnel-port 10000`
if that port already belongs to another Tailscale service.

Once synchronized, the daemon announces its public URL and exchanges peer
lists. Discovery checks public DNS addresses, TLS, network identity and
capabilities, with short-lived cached hints and bounded admission. These
checks cannot guarantee that a peer is current. Verified blockchain history
and fork choice remain the basis for the local ledger.

Peers on the same tailnet whose names resolve to private Tailscale addresses
can still be configured explicitly with `--peer`. The automatic directory
only uses addresses that resolve to publicly routable IPs.

## Enable exchange on the existing iMac

Keep the existing HTTPS route and archive directory. Add `--discover-peers`
to the existing daemon command while retaining its configured upstreams. Run
the updated bridge installer using the interpreter already set in its
LaunchAgent. The existing relay token remains in use. Publish the Mobile
Worker after the iMac serves `GET /api/v2/peers`.

### Verify Secure Instant Resume before switching releases

For the upgrade from the monitor revision `e620881` or main `2c2f053`, first test
on a consistent SQLite backup of the existing archive with its local
checkpoint key and the same signed native executable. Keep the key private.
Run this command from the new checkout, passing the old checkout, the test
archive and the existing engine as absolute paths.

```bash
python3 research/mobile-miner/migrate-monitor-checkpoint.py --community-upgrade \
  --old-root "$MAXSAVE_OLD_CHECKOUT" --data-dir "$MAXSAVE_TEST_ARCHIVE" --native "$MAXSAVE_NATIVE"
```

The dry run authenticates the checkpoint against the old source and checks
both audited source trees. Repeat with `--apply` on the test copy and verify
that the new daemon restores the checkpoint and serves the expected tip,
archive, monitor and peer endpoints. If the dry run fails on a source mismatch
or missing checkpoint, keep the current production service running and resolve
the mismatch before switching. Apply to the real archive only with its daemon
stopped. To return to the audited previous release, stop the new daemon and
authenticate the reverse migration with `--community-upgrade --rollback`
before applying it and starting the previous daemon.

Before rollout, verify the public /peers route and test between two separate
tailnets. Start a community node B, wait for its local chain to synchronize,
and verify that iMac lists B. Let desktop C learn B while iMac is reachable.
With Coin and iMac disabled only in staging, restart C and check that it
revalidates the cached address for B, then verify block and payment delivery.
To test a brand-new C during the same outage, add B to a reachable seed
directory before the test.

## Recovery and split DNS

After a successful launch, keep the relay terminal open. The supervisor checks
the foreground child and the route every ten seconds. If either disappears it
suspends announcements and retries with delays from 5 to 120 seconds. It will
not take another service's port or follow a changed Tailscale hostname. Stop
a manually launched Funnel on the selected port before running this daemon.

For automatically discovered machine.tailnet.ts.net hosts only, when the
system returns a Tailscale address and no public address, the client sends
the hostname to Google Public DNS over HTTPS for IPv4 addresses. This exposes
the hostname and client connection IP to that resolver. Only public results
are dialed, with TLS verification against the original hostname. Explicit
operator URLs still use system DNS. The fallback does not imply trust in
a peer's chain.

## Pemeriksaan kesiapan operator

Gunakan checkout terbaru dengan Python 3.12+ x64 dan dependensi proyek.
Launcher dari Coin tetap menjalankan `scripts/community-relay.py`. Saat
startup, terminal mencetak perintah untuk perangkat kedua. Pemeriksaan
otomatis membaca status lokal dan satu blok dari URL publik. Mode Funnel
menunggu alamat sendiri muncul di daftar lokal. Pemeriksaan mencoba hingga
lima kali dengan jeda 10, 20, 40, 80 dan 150 detik tanpa menghentikan relay.
`matches_local` membandingkan tinggi dan ID tip publik dengan tip lokal.
Perubahan tip di tengah pemeriksaan bisa menghasilkan perbedaan sementara.

Jalankan dari jaringan lain dengan URL relay sendiri dan tinggi minimum
yang diketahui dari node tepercaya. Ganti hostname contoh berikut.

```sh
python -B scripts/relay_readiness.py https://relay.example/api/v2/ --min-height 3240
python -B scripts/relay_readiness.py https://relay.example/api/v2/ --witness https://mobile.maxsave.workers.dev/backup/api/v2/ --min-height 3240
```

Alternatif untuk pengelola repo atau fork adalah Actions → Verify community
relay delivery → Run workflow. Gunakan hanya URL publik milik operator atau
yang diizinkan. Input dan laporan dapat terlihat di GitHub. Jangan kirim
token atau URL privat. Pengujian dari runner lain membantu memeriksa akses
eksternal. Pemeriksaan dari komputer relay sendiri tidak membuktikannya.

- `starting` berarti tip masih kosong. `unavailable` juga bisa berarti
  koneksi HTTPS langsung diblokir oleh jaringan pemeriksa.
- `serving_only` berarti satu blok berhasil diambil dan identitas serta
  hash payload cocok. `block_bytes` mengukur ukuran frame setelah dekode
  dan `block_ms` durasi permintaan. Ini belum mengukur kapasitas banyak klien.
- `listed_and_aligned` mensyaratkan semua pembanding mengembalikan alamat
  relay pada /peers serta tinggi dan tip yang sama. Hingga tiga opsi
  `--witness` dengan hostname berbeda diizinkan. Daftar alamat bisa berasal
  dari cache atau gossip. Host berbeda belum membuktikan operator independen.
- Untuk `tip_differs`, tunggu sinkronisasi lalu bandingkan kembali. Bila
  `not_listed`, cek pengumuman setelah beberapa siklus discovery. Pemeriksa
  tidak mendaftarkan alamat atau mengirim blok.
- Kode keluar 0 mensyaratkan pengiriman blok dan tinggi minimum. Bila ada
  pembanding, hasil harus `listed_and_aligned`. Gunakan
  `engine-v2/verify_archive_bootstrap.py` untuk replay penuh dengan engine
  terverifikasi. Pemeriksaan cepat tidak memvalidasi PoW atau saldo.

### HTTPS mandiri dan seed lokal

Bila sudah memiliki reverse proxy HTTPS sendiri, teruskan hanya /api/v2/
ke 127.0.0.1:18449 pada mesin yang sama. Sediakan TLS, pembatasan permintaan
dan pengawasan proxy sendiri. Pertahankan daemon pada loopback. Hentikan
launcher lama sebelum beralih. Contoh dengan dua upstream pilihan operator
dalam file JSON privat berisi array URL HTTPS yang berakhiran /api/v2/.

```sh
python -B scripts/community-relay.py --proxy-url https://relay.example/api/v2/ --peer-seeds seeds.json
```

Mode ini tidak membuka Funnel atau mengumumkan URL proxy secara otomatis.
Bagikan URL lewat seed eksplisit. Discovery tetap aktif dan dapat mengakses
direktori resmi. Opsi `--peer-seeds` juga berlaku untuk Funnel. Tanpa file
eksplisit, daemon memeriksa `~/.maxsave-public-relay/peer-seeds-v2.json`
sebelum memakai upstream bawaan. Jangan masukkan relay sendiri ke daftar.

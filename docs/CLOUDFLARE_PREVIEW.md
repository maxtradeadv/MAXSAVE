# Pratinjau PWA di Cloudflare Workers

Konfigurasi [Wrangler](../wrangler.jsonc) menargetkan Worker `coin` pada
subdomain akun `maxsave.workers.dev`. URL PWA adalah
[coin.maxsave.workers.dev](https://coin.maxsave.workers.dev/). Direktori
asetnya `pwa/`. Wallet Python dan data wallet tetap berjalan di komputer
masing-masing. [PWA Mobile](https://mobile.maxsave.workers.dev/) dan [Monitor](https://mobile.maxsave.workers.dev/monitor/) memakai paket dari konfigurasi Mobile tersendiri. [Konfigurasi Mobile](../wrangler.mobile.jsonc)

## Periksa secara lokal

Jalankan dari root repositori dengan Node.js 22.12 atau lebih baru dan npm.
Simulasi ini dapat dijalankan tanpa login Cloudflare.

```bash
npx --yes wrangler@4.166.0 deploy --dry-run
npx --yes wrangler@4.166.0 dev
```

Buka URL lokal yang dicetak oleh Wrangler. Periksa tampilan dan bahasa,
instalasi PWA, serta pemuatan ulang tanpa koneksi setelah service worker
aktif. Jalankan Wallet Online dengan `python -m maxsave.online --open` setelah dependensi Online terpasang, lalu periksa wallet di origin loopback.

## Publikasi Online

Rilis publik memakai workflow GitHub Actions dari `main`. Coin memeriksa genesis, relay, dan halaman yang disajikan. Untuk perubahan aset saja, `pwa_only=true` mengharuskan kode Worker dan resource runtime cocok dengan versi aktif sebelum lalu lintas dipindahkan. Mobile membangun ulang WASM dan cache aset, lalu memverifikasi halaman Monitor dan API.

```bash
gh workflow run wallet-preview-deploy.yml --ref main
gh workflow run mobile-research.yml --ref main -f deploy_mobile=true
gh workflow run mobile-api-diagnostic.yml --ref main
```

Pastikan halaman awal, `sw.js`, `manifest.webmanifest`, dan skrip yang
dirujuk HTML disajikan dari `coin.maxsave.workers.dev`. Buka URL baru
secara online sebelum menguji reload offline. Publikasi aset dan kesehatan API diperiksa sebagai hasil terpisah. Kuota baca Durable Objects bisa menghentikan API walau halaman berhasil disajikan.

## Rollback

Untuk memperbarui Worker `coin` yang sudah ada, catat ID versi aktif
dengan `deployments list` sebelum publikasi. Ganti
`VERSION_ID_SEBELUMNYA` pada perintah di bawah dengan ID tersebut.

```bash
npx --yes wrangler@4.166.0 rollback VERSION_ID_SEBELUMNYA
npx --yes wrangler@4.166.0 deployments list
```

Periksa versi aktif, halaman publik, dan pembaruan PWA pada profil browser
yang sudah pernah mengunjunginya.

[Dokumentasi aset statis Cloudflare](https://developers.cloudflare.com/workers/static-assets/)
· [Dokumentasi perintah Wrangler](https://developers.cloudflare.com/workers/wrangler/commands/workers/)

## Kuota preview cabang

Integrasi Workers Builds pada Worker `maxsave` membuat preview untuk cabang
PR. Preview dapat menyimpan namespace Durable Objects tersendiri untuk
`DiscoveryRelay` dan `PublicTelemetry`, bahkan setelah PR di-merge.
Worker lama `maxsave-preview` sudah dipensiunkan. Subdomain akun
`maxsave.workers.dev` tetap digunakan oleh Coin dan Mobile.

Jika build gagal karena batas namespace, periksa daftar preview pada Worker
`maxsave`. Cocokkan nama cabang lengkap dengan PR yang sudah di-merge dan
pastikan cabang belum digunakan kembali. Periksa objek tersimpan dan
ketergantungan sebelum menghapus preview yang tidak dipakai. Penghapusan
dapat menghilangkan data preview secara permanen. Periksa kembali jumlah
namespace dan jalankan ulang build PR yang gagal. Pertahankan Worker induk
dan namespace layanan aktif.

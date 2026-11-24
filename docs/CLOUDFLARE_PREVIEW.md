# Pratinjau PWA di Cloudflare Workers

Konfigurasi [Wrangler](../wrangler.jsonc) menargetkan Worker `coin` pada
subdomain akun `maxsave.workers.dev`. URL PWA adalah
[coin.maxsave.workers.dev](https://coin.maxsave.workers.dev/). Direktori
asetnya `pwa/`. Wallet Python dan data wallet tetap berjalan di komputer
masing-masing. Workflow GitHub Actions menjalankan tes dan simulasi deploy.

## Periksa secara lokal

Jalankan dari root repositori dengan Node.js 22.12 atau lebih baru dan npm.
Simulasi ini dapat dijalankan tanpa login Cloudflare.

```bash
npx --yes wrangler@4.166.0 deploy --dry-run
npx --yes wrangler@4.166.0 dev
```

Buka URL lokal yang dicetak oleh Wrangler. Periksa tampilan dan bahasa,
instalasi PWA, serta pemuatan ulang tanpa koneksi setelah service worker
aktif. Jalankan wallet lokal secara terpisah dan periksa tombol **Buka
Wallet** dengan port bawaan dan port khusus.

## Staging dan publikasi

Gunakan akun Cloudflare yang mengelola subdomain `maxsave.workers.dev`.
Login dan periksa akun aktif.

```bash
npx --yes wrangler@4.166.0 login
npx --yes wrangler@4.166.0 whoami
```

Worker `maxsave-preview` adalah sumber PWA sebelum migrasi. Untuk uji
perubahan berikutnya, staging memakai
[maxsave-preview.maxsave.workers.dev](https://maxsave-preview.maxsave.workers.dev/).

```bash
npx --yes wrangler@4.166.0 deploy --name maxsave-preview
```

Jalankan deploy dari commit yang ingin dirilis. Perintah berikut membuat
atau memperbarui Worker `coin` dan memublikasikan semua aset PWA.

```bash
npx --yes wrangler@4.166.0 deploy
```

Pastikan halaman awal, `sw.js`, `manifest.webmanifest`, dan skrip yang
dirujuk HTML disajikan dari `coin.maxsave.workers.dev`. Buka URL baru
secara online sebelum menguji reload offline. Jika PWA lama dipasang
dari domain staging, pasang ulang dari URL baru agar memakai cache
dan ikon dari origin baru.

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

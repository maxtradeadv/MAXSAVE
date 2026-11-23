# Pratinjau PWA di Cloudflare Workers

Konfigurasi [Wrangler](../wrangler.jsonc) menargetkan Worker `maxsave` untuk
[pratinjau MAXSAVE](https://maxsave.maxsave-shop.workers.dev/). Direktori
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

Gunakan akun Cloudflare yang mengelola subdomain `maxsave-shop`. Login dan
periksa akun aktif. Simpan ID versi aktif sebelum memperbarui Worker publik.

```bash
npx --yes wrangler@4.166.0 login
npx --yes wrangler@4.166.0 whoami
npx --yes wrangler@4.166.0 deployments list
```

Periksa Worker `maxsave` di dasbor, termasuk domain, rute, dan binding yang
sedang dipakai. Konfigurasi repositori tersedia untuk Worker aset statis.
Gunakan nama Worker terpisah untuk staging.

```bash
npx --yes wrangler@4.166.0 deploy --name maxsave-preview
```

Pada alamat staging yang dicetak, periksa halaman awal, `sw.js`,
`manifest.webmanifest`, skrip yang dirujuk HTML, dan halaman saat offline.
Jika staging berhasil, publikasikan commit yang sama ke Worker `maxsave`.

```bash
npx --yes wrangler@4.166.0 deploy
```

Periksa ulang halaman publik dan pastikan pengunjung lama mendapat versi
service worker baru setelah membuka ulang PWA.

## Rollback

Gunakan ID versi Worker yang dicatat sebelum publikasi. Ganti
`VERSION_ID_SEBELUMNYA` pada perintah di bawah dengan ID tersebut.

```bash
npx --yes wrangler@4.166.0 rollback VERSION_ID_SEBELUMNYA
npx --yes wrangler@4.166.0 deployments list
```

Periksa versi aktif, halaman publik, dan pembaruan PWA pada profil browser
yang sudah pernah mengunjunginya.

[Dokumentasi aset statis Cloudflare](https://developers.cloudflare.com/workers/static-assets/)
· [Dokumentasi perintah Wrangler](https://developers.cloudflare.com/workers/wrangler/commands/workers/)

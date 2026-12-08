# Pemulihan cadangan JSON wallet browser

Alat ini membuka cadangan lama `MAXSAVE-WEB-WALLET-1` untuk memverifikasi alamat publik. Jalankan server loopback dari root repositori.

```sh
python3 -m http.server --bind 127.0.0.1 8765
```

Buka [alat pemulihan lokal](http://127.0.0.1:8765/research/browser-wallet-recovery/) di browser yang mendukung Web Crypto Ed25519. Pilih cadangan JSON dan masukkan kata sandinya. Pemulihan berlangsung di browser. Untuk `wallet.pem`, buka [panduan Wallet Online](https://coin.maxsave.workers.dev/#wallet-app).

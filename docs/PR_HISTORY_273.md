# Indeks PR MAXSAVE sampai #273

[Panduan bukti lapangan](TRIAL_HISTORY.md) · [Issue #99](https://github.com/maxtradeadv/MAXSAVE/issues/99) adalah pelacak riset mobile.

Sumber GitHub Pull Requests, 179 digabung dan 93 ditutup tanpa merge. Periksa implementasi di main karena perubahan bisa masuk lewat PR pengganti atau berubah setelah merge. Judul dan status tidak membuktikan trial fisik. SHA menunjuk commit hasil merge.

## 1–49 · Riset awal dan jaringan lokal

| PR | Status | SHA | Judul |
|---|---|---|---|
| [#1](https://github.com/maxtradeadv/MAXSAVE/pull/1) | Digabung | ac4493b3 | Compare reward randomness architectures in Experiment 7 |
| [#2](https://github.com/maxtradeadv/MAXSAVE/pull/2) | Digabung | b7dc1b51 | Model reward withholding costs in a one-tip mining race |
| [#3](https://github.com/maxtradeadv/MAXSAVE/pull/3) | Digabung | 51e9810f | Model reward withholding costs in a one-tip mining race |
| [#4](https://github.com/maxtradeadv/MAXSAVE/pull/4) | Digabung | 436d947b | Model delayed reward rollback across branch reorganizations |
| [#5](https://github.com/maxtradeadv/MAXSAVE/pull/5) | Digabung | 377e68d8 | Draft MAXSAVE consensus and test capped issuance replay |
| [#6](https://github.com/maxtradeadv/MAXSAVE/pull/6) | Ditutup | — | Benchmark CPU proof-of-work hash and verification costs |
| [#7](https://github.com/maxtradeadv/MAXSAVE/pull/7) | Digabung | b9894598 | Measure native RandomX v2 mining and verification costs |
| [#8](https://github.com/maxtradeadv/MAXSAVE/pull/8) | Digabung | 800f7dff | Prototype local block validation and cumulative-work fork choice |
| [#9](https://github.com/maxtradeadv/MAXSAVE/pull/9) | Digabung | 42f53526 | Validate branch-local spends and delayed reward state |
| [#10](https://github.com/maxtradeadv/MAXSAVE/pull/10) | Digabung | 71e6d33d | Authorize local ledger spends with Ed25519 |
| [#11](https://github.com/maxtradeadv/MAXSAVE/pull/11) | Digabung | 4bbfbf8d | Exchange validated ledger blocks between loopback peers |
| [#12](https://github.com/maxtradeadv/MAXSAVE/pull/12) | Ditutup | — | Add local CPU mining and reward maturity flow |
| [#13](https://github.com/maxtradeadv/MAXSAVE/pull/13) | Ditutup | — | Add local wallet and signed transfer demo |
| [#14](https://github.com/maxtradeadv/MAXSAVE/pull/14) | Ditutup | — | Exercise three-peer local testnet reorg and restart |
| [#15](https://github.com/maxtradeadv/MAXSAVE/pull/15) | Ditutup | — | Run standalone testnet nodes with graceful checkpoint restart |
| [#16](https://github.com/maxtradeadv/MAXSAVE/pull/16) | Ditutup | — | Recover acknowledged testnet blocks after forced shutdown |
| [#17](https://github.com/maxtradeadv/MAXSAVE/pull/17) | Ditutup | — | Store and synchronize local blocks incrementally |
| [#18](https://github.com/maxtradeadv/MAXSAVE/pull/18) | Ditutup | — | Benchmark local sync and repeated node restarts |
| [#19](https://github.com/maxtradeadv/MAXSAVE/pull/19) | Ditutup | — | Measure signed testnet replay and verify competing spends |
| [#20](https://github.com/maxtradeadv/MAXSAVE/pull/20) | Ditutup | — | Model four-year MAXSAVE emission eras |
| [#21](https://github.com/maxtradeadv/MAXSAVE/pull/21) | Ditutup | — | Model first-block recovery with one surviving miner |
| [#22](https://github.com/maxtradeadv/MAXSAVE/pull/22) | Ditutup | — | Compare staged single-miner recovery schedules |
| [#23](https://github.com/maxtradeadv/MAXSAVE/pull/23) | Ditutup | — | Model recovery clock disagreement and difficulty rebound |
| [#24](https://github.com/maxtradeadv/MAXSAVE/pull/24) | Ditutup | — | Simulate repeated mining recovery cycles |
| [#25](https://github.com/maxtradeadv/MAXSAVE/pull/25) | Ditutup | — | Verify local testnet acceptance from a fresh checkout |
| [#26](https://github.com/maxtradeadv/MAXSAVE/pull/26) | Ditutup | — | Model era budgets for delayed discovery rewards |
| [#27](https://github.com/maxtradeadv/MAXSAVE/pull/27) | Ditutup | — | Compare expiry and bounded era reward carry-over |
| [#28](https://github.com/maxtradeadv/MAXSAVE/pull/28) | Ditutup | — | Measure carry-over across full-length emission eras |
| [#29](https://github.com/maxtradeadv/MAXSAVE/pull/29) | Ditutup | — | Prepare first local mining and installable MAXSAVE guide |
| [#30](https://github.com/maxtradeadv/MAXSAVE/pull/30) | Ditutup | — | Use local wallet address automatically and document transfers |
| [#31](https://github.com/maxtradeadv/MAXSAVE/pull/31) | Ditutup | — | Add a local browser wallet interface |
| [#32](https://github.com/maxtradeadv/MAXSAVE/pull/32) | Ditutup | — | Rotate local wallet passwords without changing wallet identity |
| [#33](https://github.com/maxtradeadv/MAXSAVE/pull/33) | Ditutup | — | Upgrade pip before Catalina wallet installation |
| [#34](https://github.com/maxtradeadv/MAXSAVE/pull/34) | Ditutup | — | Clarify mining reward status and show MSV amounts in wallet |
| [#35](https://github.com/maxtradeadv/MAXSAVE/pull/35) | Ditutup | — | Trial wallet transfers between two computers |
| [#36](https://github.com/maxtradeadv/MAXSAVE/pull/36) | Ditutup | — | Support private LAN block sync for two-wallet trials |
| [#37](https://github.com/maxtradeadv/MAXSAVE/pull/37) | Ditutup | — | Rename wallet balance to Saldo reward |
| [#38](https://github.com/maxtradeadv/MAXSAVE/pull/38) | Ditutup | — | Combine spendable rewards for larger wallet transfers |
| [#39](https://github.com/maxtradeadv/MAXSAVE/pull/39) | Ditutup | — | Queue transfers without automatically mining rewards |
| [#40](https://github.com/maxtradeadv/MAXSAVE/pull/40) | Ditutup | — | Send transfers immediately without releasing pending mining rewards |
| [#41](https://github.com/maxtradeadv/MAXSAVE/pull/41) | Ditutup | — | Automatically sync wallet transfers over private Wi-Fi |
| [#42](https://github.com/maxtradeadv/MAXSAVE/pull/42) | Ditutup | — | Add a separate genesis and storage profile for MSV testnet |
| [#43](https://github.com/maxtradeadv/MAXSAVE/pull/43) | Ditutup | — | Prepare isolated testnet transfer over a private VPN |
| [#44](https://github.com/maxtradeadv/MAXSAVE/pull/44) | Ditutup | — | Verify matching testnet transfers on both devices |
| [#45](https://github.com/maxtradeadv/MAXSAVE/pull/45) | Ditutup | — | Show transfer receipts directly in the receiving wallet |
| [#46](https://github.com/maxtradeadv/MAXSAVE/pull/46) | Ditutup | — | Bound testnet block frame reception |
| [#47](https://github.com/maxtradeadv/MAXSAVE/pull/47) | Ditutup | — | Look up test transfer outputs from a block hash alone |
| [#48](https://github.com/maxtradeadv/MAXSAVE/pull/48) | Ditutup | — | Verify automatic testnet catch-up after a receiver outage |
| [#49](https://github.com/maxtradeadv/MAXSAVE/pull/49) | Ditutup | — | Show automatic peer sync status in the local wallet |

## 50–98 · Preview dan migrasi wallet

| PR | Status | SHA | Judul |
|---|---|---|---|
| [#50](https://github.com/maxtradeadv/MAXSAVE/pull/50) | Digabung | b626408c | Prepare MAXSAVE public software preview |
| [#51](https://github.com/maxtradeadv/MAXSAVE/pull/51) | Ditutup | — | Present MAXSAVE philosophy and coin identity in the PWA |
| [#52](https://github.com/maxtradeadv/MAXSAVE/pull/52) | Ditutup | — | Run continuous CPU mining from the terminal |
| [#53](https://github.com/maxtradeadv/MAXSAVE/pull/53) | Ditutup | — | Pass the public wallet address directly to the CPU miner |
| [#54](https://github.com/maxtradeadv/MAXSAVE/pull/54) | Ditutup | — | Keep the public mining guide consistent after a PWA update |
| [#55](https://github.com/maxtradeadv/MAXSAVE/pull/55) | Ditutup | — | Simplify the public wallet and mining guide |
| [#56](https://github.com/maxtradeadv/MAXSAVE/pull/56) | Ditutup | — | Redesign the MAXSAVE wallet around balance and transfers |
| [#57](https://github.com/maxtradeadv/MAXSAVE/pull/57) | Ditutup | — | Add wallet language selection and inline copy actions |
| [#58](https://github.com/maxtradeadv/MAXSAVE/pull/58) | Ditutup | — | Add eleven built-in languages to MAXSAVE Wallet |
| [#59](https://github.com/maxtradeadv/MAXSAVE/pull/59) | Ditutup | — | Add eleven built-in languages to the public PWA |
| [#60](https://github.com/maxtradeadv/MAXSAVE/pull/60) | Ditutup | — | Verify testnet recovery without the initial node |
| [#61](https://github.com/maxtradeadv/MAXSAVE/pull/61) | Ditutup | — | Verify empty genesis and capped issuance |
| [#62](https://github.com/maxtradeadv/MAXSAVE/pull/62) | Ditutup | — | Verify the last miner survives a restart without peers |
| [#63](https://github.com/maxtradeadv/MAXSAVE/pull/63) | Ditutup | — | Rehearse verifiable, recoverable testnet releases |
| [#64](https://github.com/maxtradeadv/MAXSAVE/pull/64) | Ditutup | — | Verify wallet authorization and persistent balance integrity |
| [#65](https://github.com/maxtradeadv/MAXSAVE/pull/65) | Ditutup | — | Keep wallet reads from blocking miner commits |
| [#66](https://github.com/maxtradeadv/MAXSAVE/pull/66) | Ditutup | — | Consolidate fragmented rewards for large wallet transfers |
| [#67](https://github.com/maxtradeadv/MAXSAVE/pull/67) | Ditutup | — | Verify the wallet can send its entire fragmented balance |
| [#68](https://github.com/maxtradeadv/MAXSAVE/pull/68) | Ditutup | — | Reduce wallet and relay replay latency |
| [#69](https://github.com/maxtradeadv/MAXSAVE/pull/69) | Ditutup | — | Measure era budgets for an exact 100 MSV Unique Nugget |
| [#70](https://github.com/maxtradeadv/MAXSAVE/pull/70) | Ditutup | — | Scale discovery reward tiers to a 25 MSV Unique Nugget |
| [#71](https://github.com/maxtradeadv/MAXSAVE/pull/71) | Ditutup | — | Recalculate rewards around a 7 MSV Unique Nugget |
| [#72](https://github.com/maxtradeadv/MAXSAVE/pull/72) | Ditutup | — | Calculate higher tiers below a 7 MSV Unique Nugget |
| [#73](https://github.com/maxtradeadv/MAXSAVE/pull/73) | Ditutup | — | Activate variable rewards on an isolated Discovery Testnet |
| [#74](https://github.com/maxtradeadv/MAXSAVE/pull/74) | Ditutup | — | Improve live miner terminal output |
| [#75](https://github.com/maxtradeadv/MAXSAVE/pull/75) | Ditutup | — | Show mining effort and simplify the PWA introduction |
| [#76](https://github.com/maxtradeadv/MAXSAVE/pull/76) | Ditutup | — | Update MAXSAVE geometric logo and feature the 2.5% pledge |
| [#77](https://github.com/maxtradeadv/MAXSAVE/pull/77) | Ditutup | — | Restore the public PWA and add the miner terminal banner |
| [#78](https://github.com/maxtradeadv/MAXSAVE/pull/78) | Ditutup | — | Refine the terminal coin and timestamp miner rows |
| [#79](https://github.com/maxtradeadv/MAXSAVE/pull/79) | Ditutup | — | Match the terminal coin to the supplied MAXSAVE sketch |
| [#80](https://github.com/maxtradeadv/MAXSAVE/pull/80) | Ditutup | — | Allow wallet transfers during continuous mining |
| [#81](https://github.com/maxtradeadv/MAXSAVE/pull/81) | Ditutup | — | Relay wallet payments as soon as they commit |
| [#82](https://github.com/maxtradeadv/MAXSAVE/pull/82) | Ditutup | — | Explain and recover expired wallet browser sessions |
| [#83](https://github.com/maxtradeadv/MAXSAVE/pull/83) | Ditutup | — | Wait for the writer without requiring a second send click |
| [#84](https://github.com/maxtradeadv/MAXSAVE/pull/84) | Ditutup | — | Queue wallet transfers and report success or failure |
| [#85](https://github.com/maxtradeadv/MAXSAVE/pull/85) | Ditutup | — | Show transfer notices without waiting for balance refresh |
| [#86](https://github.com/maxtradeadv/MAXSAVE/pull/86) | Ditutup | — | Show inline messages for wallet transfer validation and slow requests |
| [#87](https://github.com/maxtradeadv/MAXSAVE/pull/87) | Ditutup | — | Have the active miner include signed wallet payments |
| [#88](https://github.com/maxtradeadv/MAXSAVE/pull/88) | Ditutup | — | Show explicit transfer stages and avoid accidental repeat sends |
| [#89](https://github.com/maxtradeadv/MAXSAVE/pull/89) | Ditutup | — | Clarify wallet password changes and verify authorization |
| [#90](https://github.com/maxtradeadv/MAXSAVE/pull/90) | Ditutup | — | Group wallet notices and clarify password rejection |
| [#91](https://github.com/maxtradeadv/MAXSAVE/pull/91) | Ditutup | — | Reserve transfer funds and retain outgoing receipts |
| [#92](https://github.com/maxtradeadv/MAXSAVE/pull/92) | Ditutup | — | Fix incoming payment history and trust persisted transfer outcomes |
| [#93](https://github.com/maxtradeadv/MAXSAVE/pull/93) | Ditutup | — | Unify wallet transaction history and retain failed attempts |
| [#94](https://github.com/maxtradeadv/MAXSAVE/pull/94) | Ditutup | — | Open the current Discovery wallet at its own URL |
| [#95](https://github.com/maxtradeadv/MAXSAVE/pull/95) | Ditutup | — | Show when a wallet transfer entered the queue |
| [#96](https://github.com/maxtradeadv/MAXSAVE/pull/96) | Ditutup | — | Resume the signed payment queue after wallet restart |
| [#97](https://github.com/maxtradeadv/MAXSAVE/pull/97) | Ditutup | — | Research: selected annual emission and 60-second consensus readiness |
| [#98](https://github.com/maxtradeadv/MAXSAVE/pull/98) | Digabung | 3a717641 | Calendar-based annual issuance cap for MAXSAVE |

## 100–136 · Bootstrap, pemulihan dan mobile

| PR | Status | SHA | Judul |
|---|---|---|---|
| [#100](https://github.com/maxtradeadv/MAXSAVE/pull/100) | Digabung | d1772244 | Perkuat bootstrap dan operasi desktop MAXSAVE tanpa Cloudflare |
| [#101](https://github.com/maxtradeadv/MAXSAVE/pull/101) | Digabung | 97f5c7e9 | Tambahkan failover gateway HTTPS dan cache outage mobile MAXSAVE |
| [#102](https://github.com/maxtradeadv/MAXSAVE/pull/102) | Digabung | 3f5f4571 | Verifikasi bootstrap arsip RandomX native dari jurnal kosong |
| [#103](https://github.com/maxtradeadv/MAXSAVE/pull/103) | Digabung | 7be57d51 | Uji pemulihan pengiriman blok saat receiver jarak jauh mati |
| [#104](https://github.com/maxtradeadv/MAXSAVE/pull/104) | Digabung | ffa09ae4 | Gunakan state lokal terverifikasi secara otomatis pada miner P2P |
| [#105](https://github.com/maxtradeadv/MAXSAVE/pull/105) | Ditutup | — | Tambahkan akses PWA mobile ke gateway peer HTTPS independen |
| [#106](https://github.com/maxtradeadv/MAXSAVE/pull/106) | Digabung | 76beb02f | Simpan blok mining mobile saat offline dan rekonsiliasi saat tersambung |
| [#107](https://github.com/maxtradeadv/MAXSAVE/pull/107) | Digabung | 2173771f | Percepat resume mobile dengan cache proof RandomX terautentikasi |
| [#108](https://github.com/maxtradeadv/MAXSAVE/pull/108) | Digabung | 3ae98642 | Lanjutkan Mobile PWA dari checkpoint chainstate lokal |
| [#109](https://github.com/maxtradeadv/MAXSAVE/pull/109) | Digabung | e29ea9ae | Save mobile chain checkpoints during startup verification |
| [#110](https://github.com/maxtradeadv/MAXSAVE/pull/110) | Digabung | 479e305a | Expose mobile checkpoint status and confirm durable saves |
| [#111](https://github.com/maxtradeadv/MAXSAVE/pull/111) | Digabung | 14ec4158 | Resume mobile verification without an active service worker |
| [#112](https://github.com/maxtradeadv/MAXSAVE/pull/112) | Digabung | 5dfbc6c1 | Require a locally verified tip before desktop peer sync completes |
| [#113](https://github.com/maxtradeadv/MAXSAVE/pull/113) | Digabung | a779e8dd | Run native desktop mining and peer recovery on a virtual runner |
| [#114](https://github.com/maxtradeadv/MAXSAVE/pull/114) | Digabung | 6ce0eb69 | Verify authenticated desktop restart with the peer offline |
| [#115](https://github.com/maxtradeadv/MAXSAVE/pull/115) | Digabung | 03016ec5 | Build and verify desktop preview packages in virtual CI |
| [#116](https://github.com/maxtradeadv/MAXSAVE/pull/116) | Digabung | 7d549130 | Test the desktop launcher from a fresh journal with staged seeds |
| [#117](https://github.com/maxtradeadv/MAXSAVE/pull/117) | Digabung | b7cd909d | Exercise desktop bootstrap over a certificate-verified HTTPS peer |
| [#118](https://github.com/maxtradeadv/MAXSAVE/pull/118) | Digabung | 3c0322fc | Verify the live mobile checkpoint release and relay APIs |
| [#119](https://github.com/maxtradeadv/MAXSAVE/pull/119) | Digabung | 7ef1fa61 | Verify desktop bootstrap against the existing public MAXSAVE relay |
| [#120](https://github.com/maxtradeadv/MAXSAVE/pull/120) | Digabung | d17480d8 | Start offline mobile RandomX from verified cached assets |
| [#121](https://github.com/maxtradeadv/MAXSAVE/pull/121) | Ditutup | — | Verify HTTPS archive bootstrap with local RandomX |
| [#122](https://github.com/maxtradeadv/MAXSAVE/pull/122) | Digabung | af242cea | Precache the canonical MAXSAVE mobile dashboard URL |
| [#123](https://github.com/maxtradeadv/MAXSAVE/pull/123) | Ditutup | — | Dim the disabled mobile dual-worker checkbox |
| [#124](https://github.com/maxtradeadv/MAXSAVE/pull/124) | Digabung | f3c600ce | Keep default desktop mining active during relay outages |
| [#125](https://github.com/maxtradeadv/MAXSAVE/pull/125) | Digabung | 38ca6068 | Publish the consolidated MAXSAVE desktop and mobile source |
| [#126](https://github.com/maxtradeadv/MAXSAVE/pull/126) | Digabung | 3e99876f | Restore Online Wallet transfer form and immediate reservation updates |
| [#127](https://github.com/maxtradeadv/MAXSAVE/pull/127) | Digabung | 0d9917f1 | Dim the disabled mobile dual-worker checkbox |
| [#128](https://github.com/maxtradeadv/MAXSAVE/pull/128) | Digabung | 020ebfce | Align public wallet and mining instructions with MAXSAVE Online |
| [#129](https://github.com/maxtradeadv/MAXSAVE/pull/129) | Digabung | 948e973c | Install Python dependencies for Coin release integration test |
| [#130](https://github.com/maxtradeadv/MAXSAVE/pull/130) | Digabung | acbd7394 | Recover wallet transfer status after an interrupted response |
| [#131](https://github.com/maxtradeadv/MAXSAVE/pull/131) | Digabung | bdc1a78e | Show sender and recipient in wallet history |
| [#132](https://github.com/maxtradeadv/MAXSAVE/pull/132) | Digabung | 0baf06f2 | Add HTTPS archive verification to main |
| [#133](https://github.com/maxtradeadv/MAXSAVE/pull/133) | Digabung | 4ecfb385 | Document community relay setup in the Coin PWA |
| [#134](https://github.com/maxtradeadv/MAXSAVE/pull/134) | Digabung | e9de57fc | Handle proxy responses when Genchi receiver is offline |
| [#135](https://github.com/maxtradeadv/MAXSAVE/pull/135) | Digabung | f765127a | Raise the online relay capacity to 4096 frames |
| [#136](https://github.com/maxtradeadv/MAXSAVE/pull/136) | Digabung | fdf5ad37 | Protect wallet files with Argon2id and AES-256-GCM |

## 137–172 · Wallet Online, relay dan monitor

| PR | Status | SHA | Judul |
|---|---|---|---|
| [#137](https://github.com/maxtradeadv/MAXSAVE/pull/137) | Digabung | db8494f9 | Prototype hashed addresses and ML-DSA-65 spend proofs |
| [#138](https://github.com/maxtradeadv/MAXSAVE/pull/138) | Digabung | 04d12bc1 | Prepare the desktop consensus and wallet paths for version 2 spends |
| [#139](https://github.com/maxtradeadv/MAXSAVE/pull/139) | Digabung | 71ac8e53 | Wire ML-DSA-65 into Wallet Online and bundle coordinated activation rules |
| [#140](https://github.com/maxtradeadv/MAXSAVE/pull/140) | Digabung | 62fff1fd | Simplify the Coin community relay guide by OS |
| [#141](https://github.com/maxtradeadv/MAXSAVE/pull/141) | Digabung | 016b61d6 | Schedule MAXSAVE Online ML-DSA-65 activation at block 1000 |
| [#142](https://github.com/maxtradeadv/MAXSAVE/pull/142) | Digabung | 4dc49988 | Add a read-only MAXSAVE mining monitor PWA |
| [#143](https://github.com/maxtradeadv/MAXSAVE/pull/143) | Digabung | 5f218fcf | Graph network and wallet mining rewards |
| [#144](https://github.com/maxtradeadv/MAXSAVE/pull/144) | Digabung | b4a7ca8e | Show daily cumulative blocks and rewards in dual-axis charts |
| [#145](https://github.com/maxtradeadv/MAXSAVE/pull/145) | Digabung | 64ab141a | Show archive loading progress in the mining monitor |
| [#146](https://github.com/maxtradeadv/MAXSAVE/pull/146) | Digabung | 77a09351 | Publish Coin PWA assets with an unchanged relay |
| [#147](https://github.com/maxtradeadv/MAXSAVE/pull/147) | Digabung | e1692851 | Align release documentation and Coin PWA with MAXSAVE Online |
| [#148](https://github.com/maxtradeadv/MAXSAVE/pull/148) | Digabung | 2e949b86 | Redirect the retired Coin wallet page to Wallet Online |
| [#149](https://github.com/maxtradeadv/MAXSAVE/pull/149) | Digabung | e78e7fe3 | Verify signed native engine packages in the Online launcher |
| [#150](https://github.com/maxtradeadv/MAXSAVE/pull/150) | Digabung | 45d7d02d | Complete localization for the Coin guide and Wallet Online |
| [#151](https://github.com/maxtradeadv/MAXSAVE/pull/151) | Digabung | e983e7fc | Show verified mobile cache height during relay outages |
| [#152](https://github.com/maxtradeadv/MAXSAVE/pull/152) | Digabung | a1a3fe37 | Wait for Mobile assets to propagate before verifying deployment |
| [#153](https://github.com/maxtradeadv/MAXSAVE/pull/153) | Digabung | 8a268be6 | Fail over when a configured mobile relay reaches capacity |
| [#154](https://github.com/maxtradeadv/MAXSAVE/pull/154) | Digabung | 53739ba6 | Connect Mobile to the authenticated iMac backup relay |
| [#155](https://github.com/maxtradeadv/MAXSAVE/pull/155) | Digabung | d133e670 | Use the advertised backup relay in the mining monitor |
| [#156](https://github.com/maxtradeadv/MAXSAVE/pull/156) | Digabung | 1e53d920 | Fail over MAXSAVE desktop and keep the Coin guide available |
| [#157](https://github.com/maxtradeadv/MAXSAVE/pull/157) | Digabung | 5dc7bd06 | Discover and publish community relays |
| [#158](https://github.com/maxtradeadv/MAXSAVE/pull/158) | Digabung | 0023ce08 | MAXSAVE Monitor: verified Mainnet totals and shared timeframe |
| [#159](https://github.com/maxtradeadv/MAXSAVE/pull/159) | Digabung | 4234180b | Optimize monitor refresh and chart rendering |
| [#160](https://github.com/maxtradeadv/MAXSAVE/pull/160) | Digabung | b73cdfaa | Display network hashrate estimate from verified cumulative work |
| [#161](https://github.com/maxtradeadv/MAXSAVE/pull/161) | Digabung | 7d7cf2bc | Restore lightweight persistent monitor display cache |
| [#162](https://github.com/maxtradeadv/MAXSAVE/pull/162) | Digabung | 1933a457 | Expose bounded verified-node statistics for lightweight monitoring |
| [#163](https://github.com/maxtradeadv/MAXSAVE/pull/163) | Digabung | 9198b4e0 | Connect PWA monitor to read-only native statistics gateway |
| [#164](https://github.com/maxtradeadv/MAXSAVE/pull/164) | Digabung | cdfa4074 | Add bounded conditional HTTP responses for PWA monitor statistics |
| [#165](https://github.com/maxtradeadv/MAXSAVE/pull/165) | Digabung | d5580d3d | Add explicit lightweight PWA monitor with conditional statistics |
| [#166](https://github.com/maxtradeadv/MAXSAVE/pull/166) | Digabung | 03d89c7d | Add standalone desktop mining telemetry adapter |
| [#167](https://github.com/maxtradeadv/MAXSAVE/pull/167) | Digabung | a5530d0b | Add optional private telemetry transport for PWA monitoring |
| [#168](https://github.com/maxtradeadv/MAXSAVE/pull/168) | Digabung | 30f34cd7 | Connect desktop telemetry sender and private PWA worker dashboard |
| [#169](https://github.com/maxtradeadv/MAXSAVE/pull/169) | Digabung | 32fe42a9 | Diagnose Mobile backup relay outbound failures safely |
| [#170](https://github.com/maxtradeadv/MAXSAVE/pull/170) | Digabung | b6927d5e | Immediately fail over mobile reads to iMac backup without replaying writes |
| [#171](https://github.com/maxtradeadv/MAXSAVE/pull/171) | Ditutup | — | Support legacy native peer statistics in lightweight monitor |
| [#172](https://github.com/maxtradeadv/MAXSAVE/pull/172) | Digabung | a6da0433 | Fall back to authenticated iMac telemetry during Cloudflare storage outage |

## 173–211 · Telemetri, distribusi dan Exchange Kit

| PR | Status | SHA | Judul |
|---|---|---|---|
| [#173](https://github.com/maxtradeadv/MAXSAVE/pull/173) | Digabung | c8c4d8d4 | Independent dual-relay telemetry and standalone iMac monitor |
| [#174](https://github.com/maxtradeadv/MAXSAVE/pull/174) | Digabung | 69d2724d | Polish independent iMac mining monitor |
| [#175](https://github.com/maxtradeadv/MAXSAVE/pull/175) | Digabung | bc3aa677 | Fix standalone monitor links with tracking parameters |
| [#176](https://github.com/maxtradeadv/MAXSAVE/pull/176) | Digabung | d7fc954d | Research permissionless signed mining telemetry |
| [#177](https://github.com/maxtradeadv/MAXSAVE/pull/177) | Digabung | eb773ed0 | Add observed worker share graphics without changing monitor layout |
| [#178](https://github.com/maxtradeadv/MAXSAVE/pull/178) | Digabung | 35d4fea6 | Simplify mining monitor into one primary user experience |
| [#179](https://github.com/maxtradeadv/MAXSAVE/pull/179) | Digabung | 185b3660 | Restore lightweight global and wallet monitoring line charts |
| [#180](https://github.com/maxtradeadv/MAXSAVE/pull/180) | Digabung | 03445a04 | Allow read-only monitor history via iMac bridge |
| [#181](https://github.com/maxtradeadv/MAXSAVE/pull/181) | Digabung | df568782 | Authenticate checkpoint migration across monitoring-only upgrade |
| [#182](https://github.com/maxtradeadv/MAXSAVE/pull/182) | Digabung | 8cf55a4f | Isolate public mining telemetry in iMac SQLite bridge |
| [#183](https://github.com/maxtradeadv/MAXSAVE/pull/183) | Digabung | d0594748 | Align public telemetry forwarding with backup transport |
| [#184](https://github.com/maxtradeadv/MAXSAVE/pull/184) | Digabung | 2e182467 | Show newly reported mining devices on manual refresh |
| [#185](https://github.com/maxtradeadv/MAXSAVE/pull/185) | Digabung | 259e4abc | Bypass stale HTTP cache on public telemetry forwarding |
| [#186](https://github.com/maxtradeadv/MAXSAVE/pull/186) | Digabung | e9994fcb | Recover public telemetry after offline and sleep interruptions |
| [#187](https://github.com/maxtradeadv/MAXSAVE/pull/187) | Ditutup | — | Simplify mining monitor text |
| [#188](https://github.com/maxtradeadv/MAXSAVE/pull/188) | Digabung | e6208816 | Finalize wallet-scoped monitor and clean UI on telemetry recovery main |
| [#189](https://github.com/maxtradeadv/MAXSAVE/pull/189) | Ditutup | — | Avoid false cache warnings from conditional monitor statistics requests |
| [#190](https://github.com/maxtradeadv/MAXSAVE/pull/190) | Ditutup | — | Keep wallet monitor history lightweight and activity current |
| [#191](https://github.com/maxtradeadv/MAXSAVE/pull/191) | Digabung | a63a10ac | Restore mobile sync on browsers without WebCrypto Ed25519 |
| [#192](https://github.com/maxtradeadv/MAXSAVE/pull/192) | Digabung | 6b0af588 | Restore signed device charts on browsers without native Ed25519 |
| [#193](https://github.com/maxtradeadv/MAXSAVE/pull/193) | Digabung | 4cadef2e | Resume Mobile checkpoints across configured relays and supported browsers |
| [#194](https://github.com/maxtradeadv/MAXSAVE/pull/194) | Digabung | 2aae6df5 | Bound Coin status and capacity reads to one SQLite row |
| [#195](https://github.com/maxtradeadv/MAXSAVE/pull/195) | Digabung | 8059ae8c | Reuse verified Mobile blocks when returning to Coin and show current local height |
| [#196](https://github.com/maxtradeadv/MAXSAVE/pull/196) | Digabung | 7e9dba30 | Check the secondary mining relay even when Coin is healthy |
| [#197](https://github.com/maxtradeadv/MAXSAVE/pull/197) | Digabung | 2c2f053d | Simplify 72-hour per-device hashrate cards |
| [#198](https://github.com/maxtradeadv/MAXSAVE/pull/198) | Digabung | ff81991b | Recover Tailscale Funnel after disconnect and handle same-tailnet public peers |
| [#199](https://github.com/maxtradeadv/MAXSAVE/pull/199) | Digabung | 64a462d7 | Update Coin online instructions, community relay launchers and API health indicator |
| [#200](https://github.com/maxtradeadv/MAXSAVE/pull/200) | Digabung | b8f12b46 | Align Coin PWA release check with live telemetry routing |
| [#201](https://github.com/maxtradeadv/MAXSAVE/pull/201) | Digabung | ebc534d5 | Reduce repeated checks and temporary GitHub Actions uploads |
| [#202](https://github.com/maxtradeadv/MAXSAVE/pull/202) | Digabung | 104719dd | Package MAXSAVE Desktop for three x64 platforms with offline release verification |
| [#203](https://github.com/maxtradeadv/MAXSAVE/pull/203) | Digabung | e24368ae | Stage offline-signed Desktop packages from CI without publishing |
| [#204](https://github.com/maxtradeadv/MAXSAVE/pull/204) | Digabung | c68524d4 | Add verified Desktop downloads and verification guidance in 11 languages |
| [#205](https://github.com/maxtradeadv/MAXSAVE/pull/205) | Digabung | f81e1d87 | Coin guide: optional relay backfill and offline Exchange Kit |
| [#206](https://github.com/maxtradeadv/MAXSAVE/pull/206) | Digabung | 993240dd | Recover from delayed RandomX verifier shutdown on Windows |
| [#207](https://github.com/maxtradeadv/MAXSAVE/pull/207) | Digabung | f0c3d3dd | Exchange Kit 0.2 — local deposit accounting and signed withdrawal integration |
| [#208](https://github.com/maxtradeadv/MAXSAVE/pull/208) | Digabung | 5d4ba458 | Coin PWA: document Exchange SDK and two-node tests |
| [#209](https://github.com/maxtradeadv/MAXSAVE/pull/209) | Digabung | 49a374e4 | Mobile monitor: show per-device curves only for active miners |
| [#210](https://github.com/maxtradeadv/MAXSAVE/pull/210) | Digabung | e198aeb2 | Show active miner headers and charts together and use mobile telemetry |
| [#211](https://github.com/maxtradeadv/MAXSAVE/pull/211) | Digabung | 852eb5dc | Resume mining at verified relay boundaries and bootstrap from a pinned release checkpoint |

## 212–243 · Checkpoint, arsip dan keragaman peer

| PR | Status | SHA | Judul |
|---|---|---|---|
| [#212](https://github.com/maxtradeadv/MAXSAVE/pull/212) | Digabung | b46ec946 | Cache monitor charts and select global PoW estimates by period |
| [#213](https://github.com/maxtradeadv/MAXSAVE/pull/213) | Digabung | 49927b9f | Keep network stats in one row and hide empty wallet panels |
| [#214](https://github.com/maxtradeadv/MAXSAVE/pull/214) | Digabung | 66a65b87 | Scope telemetry intervals and history to wallet and device |
| [#215](https://github.com/maxtradeadv/MAXSAVE/pull/215) | Digabung | 0bc0e5b6 | Resume partial journals and add optional independent checkpoint audits |
| [#216](https://github.com/maxtradeadv/MAXSAVE/pull/216) | Digabung | 29903a09 | Resume authenticated checkpoint suffixes and isolate invalid peer pages |
| [#217](https://github.com/maxtradeadv/MAXSAVE/pull/217) | Digabung | 656566bb | Grow indexed journals and add optional quorum checkpoint coordination and mining |
| [#218](https://github.com/maxtradeadv/MAXSAVE/pull/218) | Digabung | 5b578055 | Audit history on each miner and remove operator checkpoint voting |
| [#219](https://github.com/maxtradeadv/MAXSAVE/pull/219) | Digabung | aee0f8b9 | Recover local audits at archive boundaries and drain the desktop outbox when Coin is full |
| [#220](https://github.com/maxtradeadv/MAXSAVE/pull/220) | Digabung | cb4f96e2 | Exchange 60-block checkpoints as locally checked branch locators |
| [#221](https://github.com/maxtradeadv/MAXSAVE/pull/221) | Digabung | bcacd0c6 | Recover previously audited desktop ledger snapshots from archive peers |
| [#222](https://github.com/maxtradeadv/MAXSAVE/pull/222) | Digabung | 6b3a4e03 | Recover damaged browser audits using authenticated local history |
| [#223](https://github.com/maxtradeadv/MAXSAVE/pull/223) | Digabung | 45baea2c | Reduce catch-up requests for returning and new miners with bounded block pages |
| [#224](https://github.com/maxtradeadv/MAXSAVE/pull/224) | Digabung | 652098d2 | Avoid redundant frame downloads on checkpoint resume |
| [#225](https://github.com/maxtradeadv/MAXSAVE/pull/225) | Digabung | dcbf992b | Recover mobile sessions when the iMac relay returns HTTP 525 |
| [#226](https://github.com/maxtradeadv/MAXSAVE/pull/226) | Digabung | b286b493 | Advance the verified release to height 3060 and recover audits at exact archive boundaries |
| [#227](https://github.com/maxtradeadv/MAXSAVE/pull/227) | Digabung | 918dad1b | Prepare aligned checkpoint candidates on demand and recover archives across community peers |
| [#228](https://github.com/maxtradeadv/MAXSAVE/pull/228) | Digabung | 76d721f0 | Keep archive watch alive without public peers and allow local iMac relay reads |
| [#229](https://github.com/maxtradeadv/MAXSAVE/pull/229) | Digabung | ed2816c8 | Operate the iMac archive, verify dynamic snapshots and test offline recovery |
| [#230](https://github.com/maxtradeadv/MAXSAVE/pull/230) | Digabung | 6c19c275 | Diversify community peers and guard local archive recovery |
| [#231](https://github.com/maxtradeadv/MAXSAVE/pull/231) | Digabung | aa47cfba | Check miner audit resume, safely reload the archive LaunchAgent and profile hash gaps |
| [#232](https://github.com/maxtradeadv/MAXSAVE/pull/232) | Digabung | 334ea684 | Resume archive upgrade after macOS bootout status 36 |
| [#233](https://github.com/maxtradeadv/MAXSAVE/pull/233) | Digabung | 1d625b1c | Reduce redundant desktop cloud reads and model load at one million miners |
| [#234](https://github.com/maxtradeadv/MAXSAVE/pull/234) | Digabung | d008030e | Test independent desktop peers and overlap network I/O with mining |
| [#235](https://github.com/maxtradeadv/MAXSAVE/pull/235) | Digabung | ef99ab64 | Recover desktop peer slots after outages with bounded retries |
| [#236](https://github.com/maxtradeadv/MAXSAVE/pull/236) | Digabung | 4854776f | Preserve active desktop gossip exclusions across restart |
| [#237](https://github.com/maxtradeadv/MAXSAVE/pull/237) | Digabung | 503c9ee2 | Desktop P0 network transport, peer recovery and offline RandomX verification |
| [#238](https://github.com/maxtradeadv/MAXSAVE/pull/238) | Digabung | 34a78c40 | Verify offline peer pairs and recover audit ranges across independent sources |
| [#239](https://github.com/maxtradeadv/MAXSAVE/pull/239) | Digabung | bc1434e2 | Detect archive checkpoint rollback and export verified public replicas |
| [#240](https://github.com/maxtradeadv/MAXSAVE/pull/240) | Digabung | 57b8c201 | Self-hosted mobile mining and monitor with bounded session payloads |
| [#241](https://github.com/maxtradeadv/MAXSAVE/pull/241) | Digabung | 876c87d2 | Opt-in WebRTC cross-check of a single public relay block |
| [#242](https://github.com/maxtradeadv/MAXSAVE/pull/242) | Digabung | 7f88b6c1 | Resume partial mobile caches before historical RandomX replay |
| [#243](https://github.com/maxtradeadv/MAXSAVE/pull/243) | Digabung | 04d2ab63 | Advance desktop and mobile checkpoint to 3240 and batch 60-block release preparation |

## 244–273 · Mesh, pengujian lapangan dan kapasitas

| PR | Status | SHA | Judul |
|---|---|---|---|
| [#244](https://github.com/maxtradeadv/MAXSAVE/pull/244) | Digabung | 262d8f77 | Desktop mesh P0 recovery, verified replicas and route diversity |
| [#245](https://github.com/maxtradeadv/MAXSAVE/pull/245) | Digabung | 866dc79f | Require archive recovery tests and measure desktop mesh startup and recovery |
| [#246](https://github.com/maxtradeadv/MAXSAVE/pull/246) | Digabung | a0a2097e | Reduce desktop mesh startup traffic for matching pinned releases |
| [#247](https://github.com/maxtradeadv/MAXSAVE/pull/247) | Digabung | 58b973cf | Recover pinned checkpoints from configured peers for independent desktop startup |
| [#248](https://github.com/maxtradeadv/MAXSAVE/pull/248) | Digabung | 0abfe1aa | Persist standalone gateway health and prefer different mobile relay hosts |
| [#249](https://github.com/maxtradeadv/MAXSAVE/pull/249) | Digabung | a04a054f | Mobile resource controls, cross-tab coordination and relay delivery deadlines |
| [#250](https://github.com/maxtradeadv/MAXSAVE/pull/250) | Digabung | 0cecb28a | Monitor privacy, signed report selection and validated public snapshot failover |
| [#251](https://github.com/maxtradeadv/MAXSAVE/pull/251) | Digabung | cc020ca8 | Bound offline pruning and rehearse storage recovery |
| [#252](https://github.com/maxtradeadv/MAXSAVE/pull/252) | Digabung | f124cf62 | Independent mobile mesh continuity and local telemetry aggregation |
| [#253](https://github.com/maxtradeadv/MAXSAVE/pull/253) | Digabung | 960317a5 | Measure fresh peer-only startup through seven refused seeds and model transfer queues |
| [#254](https://github.com/maxtradeadv/MAXSAVE/pull/254) | Digabung | 25c7d939 | Reduce desktop recovery traffic and consolidate 70-item field readiness |
| [#255](https://github.com/maxtradeadv/MAXSAVE/pull/255) | Digabung | 1e5daade | Share compressed desktop checkpoint recovery across configured relays |
| [#256](https://github.com/maxtradeadv/MAXSAVE/pull/256) | Digabung | 3d420ebf | Exercise partial HTTP checkpoint recovery and balance ranges across configured operators |
| [#257](https://github.com/maxtradeadv/MAXSAVE/pull/257) | Digabung | 8c1df399 | Compare privacy-filtered desktop mesh field trials |
| [#258](https://github.com/maxtradeadv/MAXSAVE/pull/258) | Digabung | 2745ae32 | Test mesh checkpoint publication across abrupt process termination |
| [#259](https://github.com/maxtradeadv/MAXSAVE/pull/259) | Digabung | c2dfdd32 | Measure reusable SQLite pages and file size after miner pruning |
| [#260](https://github.com/maxtradeadv/MAXSAVE/pull/260) | Digabung | 40c274ed | Exchange Kit: local HTTP integration and two-node settlement exercise |
| [#261](https://github.com/maxtradeadv/MAXSAVE/pull/261) | Digabung | fbf8fc49 | Public non-custodial exchange sandbox and HTTPS contract check |
| [#262](https://github.com/maxtradeadv/MAXSAVE/pull/262) | Digabung | 4686aa2d | Relay Kit: launcher checks, external delivery verification and operator proxy option |
| [#263](https://github.com/maxtradeadv/MAXSAVE/pull/263) | Digabung | d0c14e85 | Fix workflow parsing and exercise external relay delivery before merge |
| [#264](https://github.com/maxtradeadv/MAXSAVE/pull/264) | Digabung | 490b9186 | Recover transient mobile monitor read timeouts without repeating writes |
| [#265](https://github.com/maxtradeadv/MAXSAVE/pull/265) | Digabung | 3f0bc841 | Measure effective mining throughput until historical release state matches |
| [#266](https://github.com/maxtradeadv/MAXSAVE/pull/266) | Digabung | d74004ac | Field readiness: LAN announcements, monitor fallback, mobile tab coordination and audit comparison |
| [#267](https://github.com/maxtradeadv/MAXSAVE/pull/267) | Digabung | 127821ef | Resume populated peer journals from matching release frames after upgrade |
| [#268](https://github.com/maxtradeadv/MAXSAVE/pull/268) | Digabung | fd30e671 | Reduce repeated waits when switching desktop relays with local history |
| [#269](https://github.com/maxtradeadv/MAXSAVE/pull/269) | Digabung | 39d36c87 | Align terminal timestamps and categories for mesh mining |
| [#270](https://github.com/maxtradeadv/MAXSAVE/pull/270) | Digabung | 5652705f | Start desktop mining on a validated active branch while relay history catches up |
| [#271](https://github.com/maxtradeadv/MAXSAVE/pull/271) | Digabung | 9e52dcb4 | Opt in to public device monitoring while mining through configured peers |
| [#272](https://github.com/maxtradeadv/MAXSAVE/pull/272) | Digabung | 890893f3 | Use a 76-minute active device window in the mining monitor |
| [#273](https://github.com/maxtradeadv/MAXSAVE/pull/273) | Digabung | e02c5b59 | Distribute desktop reports across trusted monitors and measure startup and telemetry load |

# MAXSAVE (MSV)

**Dig Smart, Not Just Fast.**

MAXSAVE is an independent Layer-1 research project. **MAXSAVE Online** is the public RandomX v2 network used by the desktop tools and Mobile PWA. Its current deployment is a public preview, with final release checks tracked separately.

[Public preview and test evidence](docs/PUBLIC_PREVIEW.md)

## Gunakan MAXSAVE Online

- [PWA Coin dan panduan desktop](https://coin.maxsave.workers.dev/)
- [Mining mobile untuk Safari dan Home Screen](https://mobile.maxsave.workers.dev/)
- [Monitor Mining](https://mobile.maxsave.workers.dev/monitor/)
- [Panduan instalasi dan Wallet Online](https://coin.maxsave.workers.dev/#install)

Untuk mining RandomX melalui terminal, gunakan branch `main` dan Python 3.12 atau lebih baru. Paket engine otomatis tersedia untuk Linux x64, macOS Intel, dan Windows x64.
Wallet dibuka di browser lokal. Setelah wallet terbuka, salin perintah miner yang memuat alamat publik kamu dan jalankan di Terminal lain.

```bash
git clone https://github.com/maxtradeadv/MAXSAVE.git
cd MAXSAVE
python3 -m venv .venv
.venv/bin/python -m pip install --only-binary=:all: -r requirements-online.txt
.venv/bin/python -m maxsave.online --open
```

Transfer ML-DSA-65 dijadwalkan mulai blok 1.000. Perbarui checkout dan dependensi
Online, lalu jalankan ulang wallet, miner, atau peer sebelum blok tersebut.
Jika `.venv` masih memakai Python lama, buat ulang dengan Python 3.12 atau lebih baru.
Wallet Ed25519 tetap bisa dipakai dengan alamat dan saldo yang ada. Mobile Miner menerima alamat mining hex 64 karakter. Monitor juga bisa mencari alamat transfer `msv1…`.

## Online parameters and research principles

- Online supply cap: **99,000,000 MSV**, with a **99-year** emission horizon and a **60-second** baseline block interval. Difficulty adjusts the mining pace.
- Current proposal: no premine, no founder/developer allocation or special mining privileges.
- Aim for home-CPU accessibility, while acknowledging ASIC resistance cannot be guaranteed.
- Jackpot rewards must not be grindable through miner-selected nonces, keys, identities or block withholding.
- Formal release readiness and outstanding security and device verification are tracked in [MASTER-TRACKER.md](MASTER-TRACKER.md).

## Project layout

- `docs/WHITEPAPER_v0.1.md` — original research whitepaper draft.
- `research/reward-simulation/` — experiments 1–10, Python standard library only.
- `docs/RANDOMNESS_THREAT_MODEL.md` — Experiment 7 assumptions, results and open questions.
- `docs/REWARD_WITHHOLDING.md` — Experiment 8 publication and payout model.
- `docs/REWARD_REORG.md` — Experiment 9 branch-local rewards and rollback.
- `docs/CONSENSUS_DRAFT_v0.1.md` — proposed consensus rules and Experiment 10 capped issuance.
- `research/pow-benchmark/` — CPU PoW benchmark and tests.
- `docs/CPU_POW_BENCHMARK.md` — Experiment 11 methods and measurements.
- `docs/RANDOMX_BENCHMARK.md` — Experiment 12 native RandomX build and measurements.
- `maxsave/` — local block validation, fork choice, and branch ledger.
- `docs/LOCAL_CORE.md` — local block format and validation scope.
- `docs/LOCAL_P2P.md` — loopback block exchange and integration tests.
- `docs/COMMUNITY_RELAYS.md` — desktop discovery, peer exchange and Tailscale relay setup.
- `docs/LOCAL_MINER.md` — local CPU mining demo and maturity test.
- `docs/LOCAL_WALLET.md` — ephemeral wallet and two-peer transfer demo.
- `docs/LOCAL_TESTNET.md` — three-peer reorg demo and standalone loopback node.
- `docs/SECURITY_SCOPE.md` — tested validation properties and open security assumptions.
- `AGENTS.md` — Codex instructions and project boundaries.

## Run the research

```bash
cd research/reward-simulation
python3 simulate.py
python3 emission_check.py
python3 normalized_lottery.py
python3 miner_share_simulation.py
python3 jackpot_variance_simulation.py
python3 reward_grinding_simulation.py
python3 -B randomness_architecture_comparison.py
python3 -B reward_withholding_simulation.py
python3 -B reward_reorg_simulation.py
python3 -B capped_issuance.py
python3 -B -m unittest -v
```

These are **toy simulations**, not cryptographic implementations, anti-ASIC benchmarks or consensus tests. Read `AGENTS.md` before any new work.

Run the CPU benchmark and its tests from the repository root:

```bash
cd research/pow-benchmark
python3 -B cpu_pow_benchmark.py --workers 2
python3 -B -m unittest -v
```

Run the signed local core tests from the repository root. The ledger uses
Ed25519 from the `cryptography` package.

```bash
python3 -m pip install --only-binary=:all: -r requirements-local.txt
python3 -B -m unittest discover -s tests -v
```

Try the local CPU miner after installing the local requirements.

```bash
python3 -B -m maxsave.miner
```

Try the local wallet demo after installing the same requirements.

```bash
python3 -B -m maxsave.wallet
```

Run the three-peer local testnet scenario.

```bash
python3 -B -m maxsave.testnet
```

For a clean-checkout acceptance run, see [Local testnet acceptance](docs/LOCAL_TESTNET_RELEASE.md).

Untuk mining perdana dan wallet terenkripsi, ikuti [panduan testnet lokal](docs/FIRST_MINING.md). Versi PWA tersedia di `pwa/`.

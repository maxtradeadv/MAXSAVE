# Codex instructions — MAXSAVE (MSV)

## Mission

Continue the existing MAXSAVE research project rather than generating a new coin or blockchain from scratch. Work in small, reviewable steps with reproducible evidence. The user develops on an Intel iMac (macOS Catalina 10.15.x, Python 3.8.2) and can also test on Windows. Python research scripts should run with Python 3.8 and standard library unless dependencies are documented explicitly.

## Status and proposed parameters (NOT consensus commitments)

- MAXSAVE is an independent Layer-1 cryptocurrency *research project*, ticker **MSV**.
- Target maximum supply **99,000,000 MSV**, approximate 99-year distribution horizon; proposed block interval 120 seconds.
- Proposed premine 0, founder/developer allocation 0, no founder privileges; public verification of rules.
- Home-CPU-friendly PoW and resistance to specialized-hardware domination are **goals**, not established results. `Eye Caching Hash` is only a provisional research name, not a defined cryptographic function.
- First illustrative lottery: Empty 40% / 0 raw units; Dust 30% / 0.2; Small 20% / 1; Large 7% / 10; Rare 3% / 100. Raw expected reward 3.96. No production reward schedule exists.
- Mean-calibrated expected emission does NOT enforce hard cap. Real consensus needs a deterministic cap-aware integer-unit supply rule, including edge cases, rounding and fork/reorganization handling.

## Experiments completed (toy models, not security proofs)

1. `simulate.py`: raw lottery frequencies.
2. `emission_check.py`: budget mean and emission normalization, not a cap.
3. `normalized_lottery.py`: tier multiplier mean.
4. `miner_share_simulation.py`: proportional-work winner baseline, 1% work near 1% blocks.
5. `jackpot_variance_simulation.py`: Poisson approximation for rare jackpot counts at shares 0.1%, 1%, 10%.
6. `reward_grinding_simulation.py`: deliberately vulnerable best-of-n nonce tier selection; Rare rises from ~3% (one attempt) to ~95% (100 attempts).

Check scripts instead of copying these observations as authoritative test data. Do not claim the lottery is fair or secured.

## Next job: Experiment 7 — Randomness Architecture Comparison

1. Write a short threat model in `docs/RANDOMNESS_THREAT_MODEL.md`, including nonce/header manipulation, miner self-selection, key grinding, Sybil identities, block withholding, censorship, forks, and reorgs; define attacker control and timing.
2. Add `research/reward-simulation/randomness_architecture_comparison.py` comparing (A) miner-selected header/nonce reward values, (B) delayed future-block randomness under clearly **idealized honest publication assumptions**, and (C) a *VRF-like* fixed-input baseline. The latter two should **not** be presented as secure cryptographic implementations: they are random-roll placeholders, with omitted threats explicitly listed.
3. Make the comparison reproducible with a fixed seed and Python 3.8 standard library. Include tests for deterministic outputs, probabilities and best-of-n behavior; favor efficient implementations so it runs on a 2013 iMac.
4. Document critical distinction: a VRF does not stop input/key grinding if miner can choose the input or identity. Future block hashes have withholding/fork manipulation risk. Coupling the tier to the PoW solution alone does not establish fairness or non-grindability.
5. Report pros/cons and the **unresolved protocol assumptions**. Do not implement a new cryptographic primitive or claim any option is secure.
6. Open a small PR for review rather than merging automatically; explain commands to reproduce on macOS Catalina.

## Rules

- No hardcoded private keys, wallet seed phrases, or user credentials.
- No deployment or mainnet launch, token sales, financial promises or speculative listing claims.
- Keep research scripts separate from consensus production code. All integer money and supply constraints must be audited before real use.
- Never present Monte Carlo frequencies as proofs of adversarial security or anti-ASIC resistance.
- Avoid introducing new dependencies or huge compute requirements; target compatibility with Python 3.8.
- Preserve old scripts and research results; make changes on a new branch/PR with tests and clear rationale.

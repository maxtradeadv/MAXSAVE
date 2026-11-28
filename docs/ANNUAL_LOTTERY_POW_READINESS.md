# Annual lottery and CPU PoW readiness

Continues PRs #1–4 and #6–7 with the selected annual reward table.
The exact best-of-k distribution uses 5/46/30/16/3 probabilities.
The delayed-source one-tip withholding calculation is a sensitivity model,
not an attack-proof randomness construction. A future source can still
be selected by a colluding miner; longer delays alone do not prove safety.
A VRF requires bound keys and inputs and Sybil/withholding analysis.

RandomX v2.0.1 remains the prior CPU PoW candidate. Existing native benchmark
(PR #7) pinned upstream commit aaafe71322df6602c21a5c72937ac284724ae561.
CI now exercises the existing Python benchmark wrappers on all four Python
environments. This checks wrapper behavior only, not native hashing or
ASIC resistance. Native measurements on Catalina, deterministic key schedule,
header encoding, light verification resource bounds and fork compatibility
remain required before integration. Do not substitute SHA256d on failure.

Run:
    cd research/reward-simulation
    python -B annual_lottery_risk.py
    python -B -m unittest test_annual_lottery_risk -v

No active lottery, mining algorithm, wallet, genesis or network change.

## Additional review gates

An independent seeded replay checks the analytical delayed-source model against 200,000 synthetic discoveries for each of three shares. A separate native RandomX workflow builds the previously pinned upstream revision and runs its test suite and reference digest verification in interpreter mode on Linux, Intel macOS and Windows. It does not establish Catalina compatibility, production performance or ASIC resistance. The workflow must pass before treating native compatibility as verified. No production changes.

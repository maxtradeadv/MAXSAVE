# Versioned RandomX header research contract

Previous pinned RandomX v2.0.1 native interpreter vectors passed on Linux,
Intel macOS 15 and Windows in GitHub Actions run 45587104905. This is not
evidence of Catalina compatibility or native integration into the ledger.

The next experiment separates block identity (double SHA256 of canonical
header) from proof (RandomX digest, big-endian target comparison). Header
version MSVPOW02 commits parent, payload hash, target, timestamp and nonce.
A candidate uses a branch-bound seed derived from the genesis and a past
ancestor, changing every 2048 blocks with a 64-block lookback from each
epoch boundary. These are research choices, not approved network parameters.
At 60 seconds the nominal epoch is about 34 hours. Reorgs that replace the
anchor change the seed. Real key grinding, cache bounds, native validation
cost, timestamp policy and transition rules still need review.

The explicit callable contract fails closed; mock-based tests do not verify
native RandomX. No fallback, no new genesis, no change to Discovery headers,
wallet or miner. A native adapter and full chain integration are next gates.

Run from research/pow-benchmark:
    python -B -m unittest test_pow_header_candidate -v

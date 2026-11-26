# Mobile optimization roadmap

Baseline physical iPhone 12: active average 2.65 H/s, peak 2.86 H/s, height 320 verified, zero connection/RandomX retries in reported session. No mined block acknowledged in that session.

- PWA original branding and Home Screen icons: implemented, device verification pending.
- Persistent IndexedDB relay frames: implemented, full proof replay still required on restart; only incremental network download. Measure startup time before claiming improvement.
- Network polling: 10-second interval, immediate synchronization before submission; measure stale blocks and effective throughput.
- Next: optimize SoftFloat / WASM compiler and interpreter, require exact native hash parity and measure real phone throughput.
- Next: evaluate optional two-worker mode only after memory and thermal assessment; each light worker allocates around 320 MiB initially. Default remains one worker.
- Next: investigate efficient authenticated local-state restoration without weakening proof/ledger validation, browser cache eviction recovery, and long-run relay capacity.
- Never change consensus, difficulty, genesis or wallet keys for mobile optimization.

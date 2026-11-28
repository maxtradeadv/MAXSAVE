# C04.8 shared-dataset parallel batch

Opt-in 1–4 native VMs share one read-only cache or full dataset. Each worker hashes disjoint input indices; results are emitted in input order after joins. Batches remain limited to 64 headers. Default single-thread behavior unchanged. Native smoke compares 2/4-thread results against single-thread light results, and Linux tests full-memory secure JIT parity. No parallel session or scheduler wiring yet; dataset rebuilt per batch. No global memory admission or throughput claim. CI pending. No live consensus or wallet changes.

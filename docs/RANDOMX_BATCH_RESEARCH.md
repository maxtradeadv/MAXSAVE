# Bounded cache reuse (research)

One native cache and VM per batch of 1-64 headers sharing a key. Input and output bounds and a subprocess timeout are enforced. Native smoke compares batch and single digests. This is not persistent across calls; fast mining, measured performance and ledger integration remain open. No production changes.

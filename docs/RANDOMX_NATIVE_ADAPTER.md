# Native RandomX light header adapter (research)

Uses the pinned upstream RandomX v2 C API with an explicitly selected
interpreter light VM, no SHA fallback. The C++ executable accepts exactly
a 32-byte key and a 120-byte research header. Python validates input and
output and invokes it with a timeout. CI builds the adapter on Linux,
Intel macOS and Windows and checks deterministic hashing, changed nonce,
changed key and the existing proof verification contract.

This is a one-shot research adapter, not a production miner or ledger
verifier. It initializes a cache for every call; do not expose it to
untrusted peers or use for bulk validation. A bounded persistent cache,
fast mining backend, pinned cross-platform digest fixture, resource
admission, full ledger validation and transition rules remain open.
No change to Discovery, genesis, balances or production.

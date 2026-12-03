"""Bounded single-CPU nonce search for the local test PoW."""
from dataclasses import replace

from .core import Block, Header, LOCAL_TARGET, MAX_PAYLOAD, sha256d
from .ledger import encode_payload
from .network import DISCOVERY_GENESIS_ID
from .peer import LocalPeer


NONCE_SPACE = 1 << 64
DEFAULT_ATTEMPTS = 4096


def search(parent, payload, target=LOCAL_TARGET, *, start=0, attempts=DEFAULT_ATTEMPTS):
    """Find the first valid nonce in [start, start + attempts), or return None."""
    if type(start) is not int or type(attempts) is not int:
        raise ValueError("nonce window must use integers")
    if not 0 <= start < NONCE_SPACE or not 1 <= attempts <= NONCE_SPACE - start:
        raise ValueError("nonce window exceeds the unsigned 64-bit range")
    if type(payload) is not bytes or len(payload) > MAX_PAYLOAD:
        raise ValueError("invalid block payload")

    template = Header(parent, sha256d(payload), target, start)
    prefix = template.encode()[:-8]
    for nonce in range(start, start + attempts):
        digest = sha256d(prefix + nonce.to_bytes(8, "big"))
        if int.from_bytes(digest, "big") <= target:
            return Block(replace(template, nonce=nonce), payload)
    return None


def mine_on_tip(peer, miner, tier=0, transactions=(), *, start=0, attempts=DEFAULT_ATTEMPTS, persist=None):
    """Mine and submit one block against the loopback peer's fixed local target."""
    parent = peer.tip.block.header.block_id
    payload = encode_payload(miner, 0 if peer.genesis_id == DISCOVERY_GENESIS_ID else tier, transactions)
    block = search(parent, payload, start=start, attempts=attempts)
    if block is not None:
        peer.add_on_tip(block, persist=persist)
    return block


def main():
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

    source, receiver = LocalPeer(), LocalPeer()
    owner = Ed25519PrivateKey.generate().public_key().public_bytes_raw().hex()
    with receiver.listen() as port:
        block = mine_on_tip(source, owner)
        if block is None:
            raise SystemExit("No nonce found within the default search window.")
        source.send_active_branch(port)
        if source.tip != receiver.tip:
            raise SystemExit("Local peers did not converge.")
        print(f"Height {receiver.tip.height}, nonce {block.header.nonce}, "
              f"block {block.header.block_id.hex()}")


if __name__ == "__main__":
    main()

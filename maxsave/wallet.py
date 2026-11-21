"""Wallet operations for the signed local test ledger."""
from dataclasses import dataclass

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from .ledger import CAP, spend_message
from .signing import decode_hex


@dataclass(frozen=True)
class Balance:
    spendable_next_block: int
    immature: int


class Wallet:
    def __init__(self, private_key):
        self._private_key = private_key
        self.address = private_key.public_key().public_bytes_raw().hex()

    @classmethod
    def generate(cls):
        return cls(Ed25519PrivateKey.generate())

    def _owned_coins(self, tip):
        if tip.state is not None:
            for coin_id, coin in tip.state.coins.items():
                if coin.owner == self.address:
                    yield coin_id, coin

    def balance(self, tip):
        return balance_for(self.address, tip)

    def transfer(self, tip, recipient, atoms):
        """Build a signed single-input transfer against a snapshot."""
        decode_hex(recipient, 32)
        if type(atoms) is not int or not 0 < atoms <= CAP:
            raise ValueError("invalid transfer amount")

        eligible = ((coin.atoms, coin_id) for coin_id, coin in self._owned_coins(tip)
                    if coin.unlock_height <= tip.height + 1 and coin.atoms >= atoms)
        selected = min(eligible, default=None)
        if selected is None:
            raise ValueError("no single spendable output covers this transfer")
        available, input_id = selected
        outputs = [[recipient, atoms]]
        if available > atoms:
            outputs.append([self.address, available - atoms])
        signature = self._private_key.sign(spend_message(input_id, outputs)).hex()
        return [input_id, outputs, signature]


def balance_for(address, tip):
    decode_hex(address, 32)
    spendable = immature = 0
    if tip.state is not None:
        for coin in tip.state.coins.values():
            if coin.owner == address:
                if coin.unlock_height <= tip.height + 1:
                    spendable += coin.atoms
                else:
                    immature += coin.atoms
    return Balance(spendable, immature)


def main():
    from .miner import mine_on_tip
    from .peer import LocalPeer

    sender, recipient = Wallet.generate(), Wallet.generate()
    source, receiver = LocalPeer(), LocalPeer()

    def mine(tier=0, transactions=()):
        if mine_on_tip(source, sender.address, tier, transactions) is None:
            raise SystemExit("No nonce found within the default search window.")

    mine()
    mine(tier=1)
    mine()
    transfer = sender.transfer(source.tip, recipient.address, 1)
    mine(transactions=[transfer])
    with receiver.listen() as port:
        source.send_active_branch(port)
    if receiver.tip != source.tip:
        raise SystemExit("Local peers did not converge.")
    print(f"Height {receiver.tip.height}; recipient has "
          f"{recipient.balance(receiver.tip).spendable_next_block} test atom.")


if __name__ == "__main__":
    main()

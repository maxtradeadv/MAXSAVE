"""Wallet operations for the signed local test ledger."""
from dataclasses import dataclass
from heapq import nsmallest

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from .ledger import CAP, MAX_INPUTS, spend_message
from .signing import LOCAL_GENESIS_ID, decode_hex


@dataclass(frozen=True)
class Balance:
    spendable_next_block: int
    immature: int


class FragmentedBalance(ValueError):
    def __init__(self, limit):
        self.limit = limit
        super().__init__("Saldo tersebar di terlalu banyak bagian. Kurangi jumlah per transfer.")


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

    def transfer(self, tip, recipient, atoms, *, reward_cutoff=None, genesis_id=LOCAL_GENESIS_ID):
        """Build a signed transfer using spendable outputs from the snapshot."""
        decode_hex(recipient, 32)
        inputs, outputs = self._payment(tip, recipient, atoms, reward_cutoff, MAX_INPUTS)
        signature = self._private_key.sign(spend_message(inputs, outputs, genesis_id)).hex()
        signatures = [signature] * len(inputs) if isinstance(inputs, list) else signature
        return [inputs, outputs, signatures]

    def _payment(self, tip, recipient, atoms, reward_cutoff, max_inputs):
        if type(atoms) is not int or not 0 < atoms <= CAP:
            raise ValueError("invalid transfer amount")

        eligible = [(coin.atoms, coin_id) for coin_id, coin in self._owned_coins(tip)
                    if _spendable(coin_id, coin, tip.height + 1, reward_cutoff)]
        selected = min((entry for entry in eligible if entry[0] >= atoms), default=None)
        if selected is not None:
            available, input_id = selected
            inputs = input_id
        else:
            if sum(value for value, _ in eligible) < atoms:
                raise ValueError("Saldo reward yang bisa dikirim tidak cukup.")
            available = 0
            inputs = []
            for value, coin_id in nsmallest(max_inputs, eligible, key=lambda entry: (-entry[0], entry[1])):
                inputs.append(coin_id)
                available += value
                if available >= atoms:
                    break
            if available < atoms:
                raise FragmentedBalance(available)
        outputs = [[recipient, atoms]]
        if available > atoms:
            outputs.append([self.address, available - atoms])
        return inputs, outputs

    def transfer_versioned(self, tip, recipient, atoms, *, genesis_id, reward_cutoff=None):
        from .hashed_address import ED25519
        from .hashed_spend import signing_message
        from .versioned_spend import VERSION, encode_unsigned, validate_owner

        validate_owner(recipient)
        inputs, outputs = self._payment(tip, recipient, atoms, reward_cutoff, MAX_INPUTS)
        proof = self._private_key.sign(signing_message(genesis_id, ED25519, encode_unsigned(inputs, outputs))).hex()
        witnesses = [proof] * len(inputs) if isinstance(inputs, list) else proof
        return [VERSION, [inputs, outputs, witnesses]]


def _spendable(coin_id, coin, next_height, reward_cutoff):
    if reward_cutoff is not None and coin_id.endswith(":reward"):
        next_height = min(next_height, reward_cutoff)
    return coin.unlock_height <= next_height


def balance_for(address, tip, *, reward_cutoff=None, validate_address=None):
    if validate_address is None:
        decode_hex(address, 32)
    else:
        validate_address(address)
    spendable = immature = 0
    if tip.state is not None:
        for coin_id, coin in tip.state.coins.items():
            if coin.owner == address:
                if _spendable(coin_id, coin, tip.height + 1, reward_cutoff):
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

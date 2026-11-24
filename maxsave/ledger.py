"""Branch-local accounting for the local prototype. Spends require Ed25519 authorization."""
from bisect import bisect_right
from dataclasses import dataclass
import json
from types import MappingProxyType
from typing import Mapping

from .core import GENESIS, Chain, fixed_target, sha256d
from .network import (DISCOVERY_GENESIS_ID, PUBLIC_TESTNET_GENESIS_ID, PUBLIC_TESTNET_MAX_BLOCKS,
                      PUBLIC_TESTNET_REWARD_ATOMS, PUBLIC_TESTNET_TARGET)
from .signing import LOCAL_GENESIS_ID, decode_hex, signing_message, verify_spend


CAP = 99_000_000 * 100_000_000
TARGET_BLOCKS = 26_034_485
RAW_TENTHS = (0, 2, 10, 100, 1000)
MATURITY = 2
MAX_INPUTS = 128

# Consensus values for the experimental discovery profile, in integer atoms.
DISCOVERY_TIERS = (("Empty", 0), ("Dust", 574_449_559), ("Small", 690_000_000),
                   ("Large", 699_000_000), ("Unique Nugget", 700_000_000))
DISCOVERY_BOUNDARIES = (40, 70, 90, 97)
DISCOVERY_DOMAIN = b"MSV-DISCOVERY-REWARD-v1\x00"


def discovery_tier(source_id):
    digest = sha256d(DISCOVERY_DOMAIN + source_id)
    bucket = (int.from_bytes(digest, "big") * 100) >> 256
    return DISCOVERY_TIERS[bisect_right(DISCOVERY_BOUNDARIES, bucket)]


def encode_payload(miner, tier, transactions):
    return _encode([miner, tier, transactions])


def _encode(value):
    return json.dumps(value, ensure_ascii=True, separators=(",", ":")).encode("ascii")


def spend_message(input_id, outputs, genesis_id=LOCAL_GENESIS_ID):
    return signing_message(_encode([input_id, outputs]), genesis_id)


def _payload(data):
    try:
        value = json.loads(data)
        if _encode(value) != data:
            raise ValueError("noncanonical ledger payload")
    except (ValueError, RecursionError) as exc:
        raise ValueError("invalid ledger payload") from exc
    if not isinstance(value, list) or len(value) != 3:
        raise ValueError("expected miner, tier and transactions")
    miner, tier, transactions = value
    decode_hex(miner, 32)
    if type(tier) is not int or not 0 <= tier < len(RAW_TENTHS):
        raise ValueError("invalid reward tier")
    if not isinstance(transactions, list):
        raise ValueError("transactions must be a list")
    return miner, tier, transactions


@dataclass(frozen=True)
class Coin:
    owner: str
    atoms: int
    unlock_height: int


@dataclass(frozen=True)
class LedgerState:
    issued: int
    coins: Mapping[str, Coin]
    pending_miner: str


def _apply_transaction(coins, transaction, height, genesis_id):
    if not isinstance(transaction, list) or len(transaction) != 3:
        raise ValueError("expected a signed transaction")
    inputs, outputs, signatures = transaction
    if isinstance(inputs, str):
        input_ids = [inputs]
        signature_list = [signatures]
    elif (isinstance(inputs, list) and 2 <= len(inputs) <= MAX_INPUTS
          and isinstance(signatures, list) and len(signatures) == len(inputs)):
        input_ids, signature_list = inputs, signatures
    else:
        raise ValueError("invalid transaction inputs or signatures")
    if not all(isinstance(input_id, str) for input_id in input_ids):
        raise ValueError("invalid input identifier")
    if len(set(input_ids)) != len(input_ids):
        raise ValueError("duplicate transaction input")
    sources = []
    for input_id in input_ids:
        coin = coins.get(input_id)
        if coin is None:
            raise ValueError("unknown or spent input")
        if height < coin.unlock_height:
            raise ValueError("input is immature")
        sources.append(coin)
    if not isinstance(outputs, list) or not outputs:
        raise ValueError("transaction must have outputs")
    created = {}
    unsigned = _encode([inputs, outputs])
    tx_id = sha256d(signing_message(unsigned, genesis_id)).hex()
    total = 0
    for index, output in enumerate(outputs):
        if not isinstance(output, list) or len(output) != 2:
            raise ValueError("expected an owner and amount")
        owner, amount = output
        decode_hex(owner, 32)
        if type(amount) is not int or not 0 < amount <= CAP:
            raise ValueError("invalid output amount")
        output_id = f"{tx_id}:{index}"
        if output_id in coins:
            raise ValueError("output ID collision")
        created[output_id] = Coin(owner, amount, height)
        total += amount
    if total != sum(coin.atoms for coin in sources):
        raise ValueError("outputs must equal the total input amount")
    for coin, signature in zip(sources, signature_list):
        verify_spend(coin.owner, signature, unsigned, genesis_id)
    for input_id in input_ids:
        del coins[input_id]
    coins.update(created)


def _public_testnet_target(parent):
    return PUBLIC_TESTNET_TARGET


class LedgerChain(Chain):
    """Validate branch accounting before a block can contribute work."""

    def __init__(self, target_for_parent=fixed_target, *, genesis=GENESIS):
        if genesis.header.block_id == PUBLIC_TESTNET_GENESIS_ID:
            target_for_parent = _public_testnet_target
        super().__init__(target_for_parent, genesis=genesis)

    def _next_state(self, parent, block, block_id):
        height = parent.height + 1
        discovery = self.genesis_id == DISCOVERY_GENESIS_ID
        public_testnet = self.genesis_id == PUBLIC_TESTNET_GENESIS_ID
        if public_testnet and height > PUBLIC_TESTNET_MAX_BLOCKS:
            raise ValueError("public testnet height limit reached")
        miner, tier, transactions = _payload(block.payload)
        if discovery and tier != 0:
            raise ValueError("discovery block must have zero in the reserved tier field")
        if public_testnet and (tier != 0 or transactions):
            raise ValueError("public testnet blocks require zero reserved tier and no transfers")
        previous = parent.state
        issued = previous.issued if previous else 0
        coins = dict(previous.coins) if previous else {}
        for transaction in transactions:
            _apply_transaction(coins, transaction, height, self.genesis_id)
        if public_testnet or (previous and (not discovery or parent.height <= TARGET_BLOCKS)):
            if discovery:
                _, nominal = discovery_tier(block_id)
            elif public_testnet:
                nominal = PUBLIC_TESTNET_REWARD_ATOMS
            else:
                nominal = CAP * RAW_TENTHS[tier] * 50 // (TARGET_BLOCKS * 10 * 198)
            amount = min(nominal, CAP - issued)
            if amount:
                reward_id = f"{block_id.hex()}:reward"
                owner = miner if public_testnet else previous.pending_miner
                coins[reward_id] = Coin(owner, amount, height + MATURITY)
                issued += amount
        return LedgerState(issued, MappingProxyType(coins), miner)

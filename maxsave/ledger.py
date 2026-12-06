"""Branch-local accounting for the local prototype. Spends require Ed25519 authorization."""
from bisect import bisect_right
from dataclasses import dataclass
import json
from types import MappingProxyType
from typing import Mapping

from .core import Chain, sha256d
from .annual_emission import reward as annual_reward, COMMITMENTS as ANNUAL_COMMITMENTS
from .network import DISCOVERY_GENESIS_ID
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
# Deliberately disabled until a single activation height is agreed by all nodes.
ANNUAL_ACTIVATION_HEIGHT = None
ANNUAL_DOMAIN = b"MSV-DISCOVERY-ANNUAL-v1\x00"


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
    annual_base_issued: int = -1


def _apply_transaction(coins, transaction, height, genesis_id):
    _apply_authenticated_transaction(
        coins, transaction, height, genesis_id,
        validate_owner=_validate_legacy_owner,
        transaction_message=signing_message, verify_input=verify_spend,
    )


def _validate_legacy_owner(owner):
    decode_hex(owner, 32)


def _apply_authenticated_transaction(coins, transaction, height, genesis_id, *,
                                     validate_owner, transaction_message, verify_input):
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
    tx_id = sha256d(transaction_message(unsigned, genesis_id)).hex()
    total = 0
    for index, output in enumerate(outputs):
        if not isinstance(output, list) or len(output) != 2:
            raise ValueError("expected an owner and amount")
        owner, amount = output
        validate_owner(owner)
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
        verify_input(coin.owner, signature, unsigned, genesis_id)
    for input_id in input_ids:
        del coins[input_id]
    coins.update(created)


def annual_settlement(previous, commitment_height, source_id):
    """Keep all historical commitments under their original rules."""
    activation=ANNUAL_ACTIVATION_HEIGHT
    if activation is None or commitment_height<activation:
        name,nominal=discovery_tier(source_id)
        return name,min(nominal,CAP-previous.issued) if commitment_height<=TARGET_BLOCKS else 0
    base=previous.annual_base_issued
    if base<0:
        raise ValueError("missing annual activation state")
    bucket=(int.from_bytes(sha256d(ANNUAL_DOMAIN+source_id),"big")*100)>>256
    name,_,paid=annual_reward(CAP-base,commitment_height-activation+1,bucket,previous.issued-base)
    return name,paid


class LedgerChain(Chain):
    """Validate branch accounting before a block can contribute work."""

    def _next_state(self, parent, block, block_id):
        miner, tier, transactions = _payload(block.payload)
        discovery = self.genesis_id == DISCOVERY_GENESIS_ID
        if discovery and tier != 0:
            raise ValueError("discovery block must have zero in the reserved tier field")
        previous = parent.state
        issued = previous.issued if previous else 0
        coins = dict(previous.coins) if previous else {}
        height = parent.height + 1
        for transaction in transactions:
            _apply_transaction(coins, transaction, height, self.genesis_id)
        base=previous.annual_base_issued if previous else -1
        if previous:
            if discovery:
                _, amount = annual_settlement(previous,parent.height,block_id)
            else:
                nominal = CAP * RAW_TENTHS[tier] * 50 // (TARGET_BLOCKS * 10 * 198)
                amount = min(nominal, CAP - issued)
            if amount:
                reward_id = f"{block_id.hex()}:reward"
                coins[reward_id] = Coin(previous.pending_miner, amount, height + MATURITY)
                issued += amount
        if discovery and ANNUAL_ACTIVATION_HEIGHT is not None and height==ANNUAL_ACTIVATION_HEIGHT:
            base=issued
        return LedgerState(issued, MappingProxyType(coins), miner,base)

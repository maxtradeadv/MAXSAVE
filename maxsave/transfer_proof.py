"""Read a transfer receipt from the validated active test chain."""
from decimal import Decimal
import json

from .core import sha256d
from .ledger import CAP, spend_message
from .signing import decode_hex


def inspect_block(peer, block_hex):
    """List public transaction outputs from one block on the active branch."""
    block_id = decode_hex(block_hex, 32)
    chain = peer.active_blocks()
    for height, block in enumerate(chain, 1):
        if block.header.block_id != block_id:
            continue
        _, _, transactions = json.loads(block.payload)
        records = []
        for inputs, outputs, _ in transactions:
            tx_id = sha256d(spend_message(inputs, outputs, peer.genesis_id)).hex()
            for index, (recipient, atoms) in enumerate(outputs):
                records.append({"output": f"{tx_id}:{index}", "recipient": recipient,
                                "atoms": atoms, "msv": f"{Decimal(atoms) / 100_000_000:.8f}"})
        return {"genesis": peer.genesis_id.hex(), "block": block_hex, "height": height,
                "confirmations": len(chain) - height + 1, "outputs": records}
    raise ValueError("Hash blok belum ada di rantai aktif pada komputer ini.")


def transfer_receipt(peer, block_hex, recipient, atoms):
    decode_hex(recipient, 32)
    if type(atoms) is not int or not 0 < atoms <= CAP:
        raise ValueError("Jumlah atom harus bilangan bulat positif.")
    inspected = inspect_block(peer, block_hex)
    matches = [record["output"] for record in inspected["outputs"]
               if record["recipient"] == recipient and record["atoms"] == atoms]
    if not matches:
        raise ValueError("Alamat atau jumlah tidak cocok. Jalankan chain-proof dengan hash saja untuk melihat isi blok.")
    return {**inspected, "recipient": recipient, "atoms_per_output": atoms, "outputs": matches}


def recent_wallet_outputs(peer, address, limit=10):
    """Return received payments, excluding a wallet's change and consolidations."""
    chain = peer.active_entries()
    results = []
    for height in range(len(chain) - 1, 0, -1):
        block = chain[height].block
        _, _, transactions = json.loads(block.payload)
        if not transactions:
            continue
        parent = chain[height - 1].state
        previous = parent.coins if parent else {}
        created_owners = {}
        incoming = []
        for inputs, outputs, _ in transactions:
            input_ids = (inputs,) if isinstance(inputs, str) else inputs
            owners = {created_owners[input_id] if input_id in created_owners else previous[input_id].owner
                      for input_id in input_ids}
            if address not in owners:
                incoming.append(([atoms for owner, atoms in outputs if owner == address], sorted(owners)))
            if len(transactions) > 1:
                tx_id = sha256d(spend_message(inputs, outputs, peer.genesis_id)).hex()
                created_owners.update((f"{tx_id}:{index}", owner)
                                      for index, (owner, _) in enumerate(outputs))
        for amounts, senders in reversed(incoming):
            for atoms in amounts:
                results.append({"height": height, "block": block.header.block_id.hex(),
                                "atoms": str(atoms), "senders": senders})
                if len(results) == limit:
                    return results
    return results

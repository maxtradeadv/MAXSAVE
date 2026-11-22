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
    """Return recent confirmed transfers to this address, including change."""
    chain = peer.active_blocks()
    results = []
    for height in range(len(chain), 0, -1):
        block = chain[height - 1]
        _, _, transactions = json.loads(block.payload)
        block_hex = None
        for _, outputs, _ in reversed(transactions):
            for owner, atoms in outputs:
                if owner != address:
                    continue
                if block_hex is None:
                    block_hex = block.header.block_id.hex()
                results.append({"height": height, "block": block_hex, "atoms": str(atoms)})
                if len(results) == limit:
                    return results
    return results

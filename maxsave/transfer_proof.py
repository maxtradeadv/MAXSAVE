"""Read a transfer receipt from the validated active test chain."""
import json

from .core import sha256d
from .ledger import CAP, spend_message
from .signing import decode_hex


def transfer_receipt(peer, block_hex, recipient, atoms):
    block_id = decode_hex(block_hex, 32)
    decode_hex(recipient, 32)
    if type(atoms) is not int or not 0 < atoms <= CAP:
        raise ValueError("Jumlah atom harus bilangan bulat positif.")
    chain = peer.active_blocks()
    for height, block in enumerate(chain, 1):
        if block.header.block_id != block_id:
            continue
        _, _, transactions = json.loads(block.payload)
        matches = []
        for inputs, outputs, _ in transactions:
            output_indexes = [index for index, output in enumerate(outputs)
                              if output == [recipient, atoms]]
            if output_indexes:
                tx_id = sha256d(spend_message(inputs, outputs, peer.genesis_id)).hex()
                matches.extend(f"{tx_id}:{index}" for index in output_indexes)
        if not matches:
            raise ValueError("Blok aktif tidak memuat output dengan alamat dan jumlah tersebut.")
        return {"genesis": peer.genesis_id.hex(), "block": block_hex, "height": height,
                "confirmations": len(chain) - height + 1, "recipient": recipient,
                "atoms_per_output": atoms, "outputs": matches}
    raise ValueError("Hash blok belum ada di rantai aktif pada komputer ini.")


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

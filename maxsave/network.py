"""Identifiers and storage locations for the two test profiles."""
from pathlib import Path

from .core import GENESIS, MAX_TARGET, ZERO_ID, Block, Header, sha256d


TESTNET_PAYLOAD = b"MAXSAVE isolated testnet v1"
TESTNET_GENESIS = Block(Header(ZERO_ID, sha256d(TESTNET_PAYLOAD), MAX_TARGET, 0),
                        TESTNET_PAYLOAD)
NETWORKS = {"local": GENESIS, "testnet": TESTNET_GENESIS}


def default_data_dir(network):
    return Path.home() / (".maxsave-local" if network == "local" else ".maxsave-testnet")

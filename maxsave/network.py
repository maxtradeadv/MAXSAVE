"""Identifiers and storage locations for the test profiles."""
from pathlib import Path

from .core import GENESIS, MAX_TARGET, ZERO_ID, Block, Header, sha256d


TESTNET_PAYLOAD = b"MAXSAVE isolated testnet v1"
TESTNET_GENESIS = Block(Header(ZERO_ID, sha256d(TESTNET_PAYLOAD), MAX_TARGET, 0),
                        TESTNET_PAYLOAD)
DISCOVERY_PAYLOAD = b"MAXSAVE discovery testnet v1"
DISCOVERY_GENESIS = Block(Header(ZERO_ID, sha256d(DISCOVERY_PAYLOAD), MAX_TARGET, 0),
                          DISCOVERY_PAYLOAD)
DISCOVERY_GENESIS_ID = DISCOVERY_GENESIS.header.block_id
PUBLIC_TESTNET = "public-testnet"
PUBLIC_TESTNET_PAYLOAD = b"MAXSAVE public bootstrap testnet v1"
PUBLIC_TESTNET_GENESIS = Block(
    Header(ZERO_ID, sha256d(PUBLIC_TESTNET_PAYLOAD), MAX_TARGET, 0),
    PUBLIC_TESTNET_PAYLOAD,
)
PUBLIC_TESTNET_GENESIS_ID = PUBLIC_TESTNET_GENESIS.header.block_id
PUBLIC_TESTNET_TARGET = (1 << 240) - 1
PUBLIC_TESTNET_MAX_BLOCKS = 2048
PUBLIC_TESTNET_REWARD_ATOMS = 100_000_000
NETWORKS = {"local": GENESIS, "testnet": TESTNET_GENESIS, "discovery": DISCOVERY_GENESIS}
NETWORK_LABELS = {"local": "local-test", "testnet": "isolated-testnet",
                  "discovery": "discovery-testnet"}


def default_data_dir(network):
    directories = {"local": ".maxsave-local", "testnet": ".maxsave-testnet",
                   "discovery": ".maxsave-discovery", PUBLIC_TESTNET: ".maxsave-public-testnet"}
    return Path.home() / directories[network]

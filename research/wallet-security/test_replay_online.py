from dataclasses import replace
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from replay_online import (
    GENESIS, GENESIS_TIME, INITIAL_TARGET, POW_LIMIT, InactiveUpgradeChain,
    ResearchJournal, compare_history, journal_rows,
)
from pow_header_candidate import ResearchHeader
from maxsave.ledger import encode_payload


def synthetic_proof(key, raw):
    return bytes(32)


def block_one():
    payload = encode_payload("01" * 32, 0, [])
    header = ResearchHeader(GENESIS, sha256(payload).digest(), INITIAL_TARGET, GENESIS_TIME + 60, 0)
    return header, payload


class OnlineReplayTests(unittest.TestCase):
    def test_read_only_journal_matches_both_validators(self):
        header, payload = block_one()
        with TemporaryDirectory() as directory:
            path = Path(directory) / "archive.sqlite3"
            with ResearchJournal(path, GENESIS, GENESIS_TIME, INITIAL_TARGET, synthetic_proof,
                                 pow_limit=POW_LIMIT) as source:
                source.accept(header.encode(), payload, local_time=header.timestamp)
            original = path.read_bytes()
            with journal_rows(path) as rows:
                report = compare_history(rows, synthetic_proof, min_height=1)
            self.assertEqual(report["tip"], header.block_id.hex())
            self.assertEqual(report["height"], 1)
            self.assertEqual(path.read_bytes(), original)

    def test_detects_ledger_divergence_even_with_identical_header(self):
        header, payload = block_one()
        row = (1, header.block_id, header.encode(), payload)
        original = InactiveUpgradeChain.next_state

        def altered(chain, parent, data, block_id):
            return replace(original(chain, parent, data, block_id), pending_miner="02" * 32)

        with patch.object(InactiveUpgradeChain, "next_state", altered):
            with self.assertRaisesRegex(ValueError, "ledger diverged at online frame 1"):
                compare_history([row], synthetic_proof, min_height=1)

    def test_inactive_candidate_rejects_version_two_at_any_height(self):
        chain = InactiveUpgradeChain(GENESIS, GENESIS_TIME, INITIAL_TARGET, synthetic_proof,
                                     pow_limit=POW_LIMIT)
        with self.assertRaisesRegex(ValueError, "inactive"):
            chain.apply_transaction({}, [2, []], 10000)

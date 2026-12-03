from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "engine-v2"))
import online_node


class MinerResumeDefaultTest(unittest.TestCase):
    def test_resume_policy_reaches_miner_journal(self):
        checkpoint = (bytes(32), bytes(32))
        independent = ["--peer", "https://peer.example/api/v2/"]
        scenarios = (
            ("independent", independent, None, checkpoint),
            ("opt out", independent + ["--no-secure-resume"], None, None),
            ("cache unavailable", independent, OSError("cache unavailable"), None),
            ("default cloud relay", [], None, checkpoint),
            ("cloud relay opt out", ["--no-secure-resume"], None, None),
            ("cloud relay cache unavailable", [], OSError("cache unavailable"), None),
            ("mixed peers and relay", independent + ["--cloud-gateway"], None, None),
            ("explicit mixed opt in", independent + ["--cloud-gateway", "--secure-resume"], None, checkpoint),
        )
        for name, options, error, expected in scenarios:
            with self.subTest(name=name), TemporaryDirectory() as folder:
                args = ["miner", "--native", "test-engine", "--address", "a" * 64,
                        "--data-dir", folder, "--wallet-data-dir", folder] + options
                with patch.object(sys, "argv", args), redirect_stdout(StringIO()), patch.object(online_node, "Basket"), (
                    patch("chainstate_store.runtime_checkpoint", return_value=checkpoint,
                          side_effect=error)
                ), patch.object(online_node, "ResearchJournal",
                                side_effect=RuntimeError("journal boundary")) as journal:
                    with self.assertRaisesRegex(RuntimeError, "journal boundary"):
                        online_node.main()
                self.assertEqual(journal.call_args.kwargs["checkpoint"], expected)
                self.assertEqual(journal.call_args.kwargs["checkpoint_interval"],
                                 32 if expected is not None else 0)

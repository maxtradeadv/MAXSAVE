from contextlib import ExitStack, redirect_stderr, redirect_stdout
from io import StringIO
import json
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from maxsave.local import create_wallet as create_legacy_wallet
from maxsave.online import main
from maxsave.pq_wallet import WALLET_FILENAME


class DesktopPreparationTests(unittest.TestCase):
    def test_create_and_recover_disposable_wallet_without_contacting_relay(self):
        with TemporaryDirectory() as directory:
            path = Path(directory)
            original = path / "wallet.pem"
            create_legacy_wallet(original, b"legacy test password")
            legacy_bytes = original.read_bytes()

            def run(action, folder, passwords):
                output, errors = StringIO(), StringIO()
                with ExitStack() as stack:
                    stack.enter_context(patch("maxsave.pq_wallet.getpass", side_effect=passwords))
                    stack.enter_context(patch("maxsave.online.urllib.request.urlopen", side_effect=AssertionError("network call")))
                    stack.enter_context(redirect_stdout(output))
                    stack.enter_context(redirect_stderr(errors))
                    status = main(["--prepare-pq-wallet", action, "--data-dir", str(folder)])
                return status, output.getvalue(), errors.getvalue()

            status, output, errors = run("create", path, ["a staging password"] * 2)
            self.assertEqual(status, 0, errors)
            created = json.loads(output)
            self.assertTrue(created["address"].startswith("msv1z"))
            self.assertFalse(created["online_receive_enabled"])
            self.assertEqual(original.read_bytes(), legacy_bytes)

            backup = path / "backup"
            backup.mkdir()
            shutil.copyfile(path / WALLET_FILENAME, backup / WALLET_FILENAME)
            status, output, errors = run("open", backup, ["a staging password"])
            self.assertEqual(status, 0, errors)
            self.assertEqual(json.loads(output), created)

            status, output, errors = run("open", backup, ["wrong password"])
            self.assertEqual(status, 1)
            self.assertFalse(output)
            self.assertIn("invalid wallet password", errors)

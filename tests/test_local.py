from contextlib import redirect_stdout
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from maxsave.local import create_wallet, main, open_wallet
from maxsave.wallet import Wallet


def run(data_dir, *args):
    output = StringIO()
    with redirect_stdout(output):
        main(["--data-dir", str(data_dir), *args])
    return output.getvalue().splitlines()


class LocalCommandsTests(unittest.TestCase):
    def test_wallet_persistence_never_overwrites_existing_file(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "wallet.pem"
            password = Wallet.generate().address.encode()
            wallet = create_wallet(path, password)
            original = path.read_bytes()
            self.assertIn(b"BEGIN ENCRYPTED PRIVATE KEY", original)
            self.assertEqual(open_wallet(path, password).address, wallet.address)
            with self.assertRaises(ValueError):
                open_wallet(path, b"wrong")
            with self.assertRaises(FileExistsError):
                create_wallet(path, password)
            self.assertEqual(path.read_bytes(), original)

    def test_mine_mature_reopen_and_send(self):
        recipient = Wallet.generate().address
        with TemporaryDirectory() as directory:
            path = Path(directory)
            password = Wallet.generate().address
            with patch("maxsave.local.getpass", return_value=password):
                address, = run(path, "wallet-create")
                self.assertEqual(run(path, "wallet-open"), [address])
                first, funds = map(json.loads, run(path, "mine"))
                self.assertEqual(first["height"], 1)
                self.assertEqual(funds["immature_atoms"], 0)
                outputs = run(path, "mine", "--blocks", "3")
                funds = json.loads(outputs[-1])
                self.assertEqual(funds["height"], 4)
                self.assertGreater(funds["spendable_next_block_atoms"], 0)
                self.assertGreater(funds["immature_atoms"], 0)
                self.assertEqual(json.loads(run(path, "balance")[0]), funds)
                run(path, "send", recipient, "1")
                received, = map(json.loads, run(path, "balance", recipient))
                self.assertEqual(received["spendable_next_block_atoms"], 1)
                self.assertEqual(received["height"], 5)


    def test_wallet_open_repairs_public_metadata_for_existing_wallet(self):
        with TemporaryDirectory() as directory:
            path = Path(directory)
            password = Wallet.generate().address
            existing = create_wallet(path / "wallet.pem", password.encode())
            with patch("maxsave.local.getpass", return_value=password):
                self.assertEqual(run(path, "wallet-open"), [existing.address])
            data = json.loads(run(path, "mine")[0])
            self.assertEqual(data["height"], 1)
            self.assertEqual(json.loads(run(path, "balance")[0])["address"], existing.address)


if __name__ == "__main__":
    unittest.main()

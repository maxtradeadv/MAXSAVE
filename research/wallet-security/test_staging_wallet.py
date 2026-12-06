from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from maxsave.wallet_file import decrypt_key
from staging_wallet import WALLET_FILENAME, address_for, create_wallet, open_wallet


class StagingWalletTests(unittest.TestCase):
    def test_backup_restore_wrong_password_and_file_collision(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            path = root / WALLET_FILENAME
            password = b"staging test password"
            key = create_wallet(root, password)
            saved = path.read_bytes()
            with self.assertRaises(ValueError):
                open_wallet(root, b"wrong password")
            with self.assertRaises(ValueError):
                decrypt_key(saved, password)
            with self.assertRaises(FileExistsError):
                create_wallet(root, password)
            self.assertEqual(path.read_bytes(), saved)

            backup = root / "restore"
            backup.mkdir()
            (backup / WALLET_FILENAME).write_bytes(saved)
            restored = open_wallet(backup, password)
            self.assertEqual(address_for(restored), address_for(key))
            signature = restored.sign(b"staging restore")
            key.public_key().verify(signature, b"staging restore")
            damaged = saved[:-1] + bytes([saved[-1] ^ 1])
            (backup / WALLET_FILENAME).write_bytes(damaged)
            with self.assertRaises(ValueError):
                open_wallet(backup, password)

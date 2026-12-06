from contextlib import closing, redirect_stdout
from io import StringIO
import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from maxsave.block_store import BlockStore
from maxsave.core import sha256d
from maxsave.local import (
    _mining_line, change_wallet_password, create_wallet, main,
    open_wallet, prepare_mining_payment, wallet_writer,
)
from maxsave.wallet import Wallet
from maxsave.wallet_file import encrypt_key
from maxsave.wallet_ui import WalletSession


def run(data_dir, *args):
    output = StringIO()
    with redirect_stdout(output):
        main(["--data-dir", str(data_dir), *args])
    return output.getvalue().splitlines()


class LocalCommandsTests(unittest.TestCase):
    def test_continuous_miner_records_rewards_and_releases_writer_on_interrupt(self):
        with TemporaryDirectory() as directory:
            path = Path(directory)
            with patch("maxsave.local.getpass", return_value=Wallet.generate().address):
                address, = run(path, "wallet-create")

            def check_writer_blocked():
                with self.assertRaisesRegex(ValueError, "sedang menyimpan"):
                    with wallet_writer(path):
                        self.fail("a second writer acquired the directory")

            with patch("maxsave.local.sleep", side_effect=[None, None, None, KeyboardInterrupt]), \
                    patch("maxsave.miner.sha256d", wraps=sha256d) as digest:
                lines = run(path, "mine-cpu")
            blocks = [json.loads(line) for line in lines if line.startswith("{")]
            self.assertEqual([block["height"] for block in blocks], [1, 2, 3, 4])
            self.assertEqual(sum(block["hash_attempts"] for block in blocks), digest.call_count - len(blocks))
            self.assertEqual(sum(block["failed_hashes"] for block in blocks),
                             digest.call_count - 2 * len(blocks))
            self.assertEqual(blocks[-1]["balance"]["address"], address)
            self.assertGreater(blocks[-1]["balance"]["spendable_next_block_atoms"], 0)
            self.assertEqual(BlockStore(path / "blocks.sqlite3").restore().tip.height, 4)
            with wallet_writer(path):
                check_writer_blocked()

    def test_wallet_can_send_between_blocks_without_stopping_continuous_miner(self):
        with TemporaryDirectory() as directory:
            path = Path(directory)
            wallet = WalletSession(path, network="testnet")
            password = Wallet.generate().address
            wallet.call("create", {"password": password, "confirmation": password})
            for _ in range(2):
                wallet.call("mine", {"blocks": 10})
            recipient = Wallet.generate().address
            results = []

            def between_blocks(_):
                if results:
                    raise KeyboardInterrupt
                results.append(wallet.call("send", {"password": password,
                                                     "recipient": recipient, "atoms": "1"}))

            with patch("maxsave.local.sleep", side_effect=between_blocks):
                lines = run(path, "--network", "testnet", "mine-cpu", "--format", "json")
            mined = [json.loads(line) for line in lines if line.startswith("{")]
            self.assertEqual([block["height"] for block in mined], [21, 23])
            self.assertEqual(results[0]["height"], 22)
            self.assertEqual(results[0]["recipient_balance"]["spendable_next_block_atoms"], "1")

            store = BlockStore(wallet.store_path, genesis=wallet.genesis)
            tip = store.restore().tip
            self.assertEqual(tip.block.header.parent.hex(), results[0]["last_block"])
            self.assertEqual(tip.block.header.block_id.hex(), mined[-1]["block"])

    def test_continuous_miner_retries_locked_transfer_commit(self):
        with TemporaryDirectory() as directory:
            path = Path(directory)
            sender, recipient = Wallet.generate(), Wallet.generate()
            store = BlockStore(path / "blocks.sqlite3")
            run(path, "mine", sender.address, "--blocks", "20")
            peer = store.restore()
            initial_height = peer.tip.height
            signed = prepare_mining_payment(peer, store, sender, recipient.address, 1)
            submitted_at = "2026-11-23T13:27:02+00:00"
            with closing(sqlite3.connect(store.path)) as reader:
                pauses = iter(("queue transfer", "locked", "transfer saved", "next block saved"))

                def between_attempts(_):
                    stage = next(pauses)
                    if stage == "queue transfer":
                        store.queue_mining_payment(signed, submitted_at)
                        reader.execute("BEGIN")
                        reader.execute("SELECT COUNT(*) FROM blocks").fetchone()
                    elif stage == "locked":
                        self.assertEqual(store.restore().tip.height, initial_height + 1)
                        self.assertEqual(store.mining_payment(), (signed, None, 0, submitted_at))
                        self.assertEqual(store.payment_receipts(), [])
                        reader.rollback()
                    elif stage == "next block saved":
                        raise KeyboardInterrupt

                with patch("maxsave.local.sleep", side_effect=between_attempts):
                    lines = run(path, "mine-cpu", sender.address, "--format", "json")

            mined = [json.loads(line) for line in lines if line.startswith("{")]
            self.assertEqual([block["height"] for block in mined],
                             [initial_height + 1, initial_height + 2, initial_height + 3])
            receipt, = map(json.loads, store.payment_receipts())
            self.assertEqual((receipt["height"], receipt["recipient"], receipt["atoms"]),
                             (initial_height + 2, recipient.address, "1"))
            self.assertEqual(store.restore().tip.height, initial_height + 3)

    def test_continuous_miner_pays_explicit_address(self):
        recipient = Wallet.generate().address
        with TemporaryDirectory() as directory:
            path = Path(directory)
            with patch("maxsave.local.sleep", side_effect=[None, None, None, KeyboardInterrupt]):
                lines = run(path, "mine-cpu", recipient)
            self.assertIn(recipient, lines[0])
            funds, = map(json.loads, run(path, "balance", recipient))
            self.assertGreater(funds["spendable_next_block_atoms"], 0)

    def test_miner_table_and_color_keep_decimal_rewards_readable(self):
        with TemporaryDirectory() as directory:
            path = Path(directory)
            address = Wallet.generate().address
            with patch("maxsave.local.sleep", side_effect=KeyboardInterrupt):
                lines = run(path, "mine-cpu", "--format", "table", address)
            banner = "\n".join(lines)
            self.assertIn("MAXSAVE · MSV", banner)
            self.assertIn("Filosofi.", banner)
            self.assertIn("Ikrar 2,5%", banner)
            self.assertIn("*******", banner)
            self.assertIn("**@@@@@@@**", banner)
            self.assertIn(r"|\ /|", banner)
            self.assertIn("<>", banner)
            self.assertIn(r".|\ /|.", banner)
            self.assertIn("| V |", banner)
            self.assertIn("==", banner)
            heading = next(index for index, line in enumerate(lines) if "Hash gagal" in line)
            self.assertTrue(lines[heading].startswith("Tanggal dan jam"))
            self.assertRegex(lines[heading + 1],
                             r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2} \| DITEMUKAN +\| +1 \| [a-f0-9]{12} \| +[0-9]+")
            self.assertNotIn("\033", banner)

        result = {"height": 10, "block": "1" * 64, "nonce": 27,
                  "settled_reward": {"tier": "Unique Nugget", "atoms": 700_000_000}}
        line = _mining_line(result, {"spendable_next_block_atoms": 123}, color=True)
        self.assertIn("\033[32mDITEMUKAN\033[0m", line)
        self.assertIn("\033[1;33mUnique Nugget\033[0m", line)
        self.assertIn("111111111111 |         27 |", line)
        self.assertIn("7.00000000 | 0.00000123 MSV", line)

    def test_large_transfer_combines_rewards_in_one_wallet_action(self):
        recipient = Wallet.generate().address
        with TemporaryDirectory() as directory:
            path = Path(directory)
            password = Wallet.generate().address
            with patch("maxsave.local.getpass", return_value=password):
                run(path, "wallet-create")
                run(path, "mine", "--blocks", "250")
                before, = map(json.loads, run(path, "balance"))
                amount = 47 * 100_000_000
                store_path = path / "blocks.sqlite3"

                # Abort the final insert after the first staged block is written.
                # SQLite must roll back both the batch and the balance policy.
                store = BlockStore(store_path)
                prior = store.restore().tip
                with closing(sqlite3.connect(store_path)) as connection, connection:
                    connection.execute("""
                        CREATE TRIGGER fail_transfer_batch BEFORE INSERT ON blocks
                        WHEN (SELECT count(*) FROM blocks) > 250
                        BEGIN SELECT RAISE(ABORT, 'test commit failure'); END
                    """)
                with self.assertRaises(SystemExit):
                    run(path, "send", recipient, str(amount))
                self.assertEqual(store.restore().tip, prior)
                self.assertIsNone(store.reward_cutoff())
                with closing(sqlite3.connect(store_path)) as connection, connection:
                    connection.execute("DROP TRIGGER fail_transfer_batch")

                result, after = map(json.loads, run(path, "send", recipient, str(amount)))
            self.assertEqual(result["confirmed_transfer"], {"recipient": recipient, "atoms": str(amount)})
            self.assertGreater(result["height"], 251)
            self.assertEqual(after["spendable_next_block_atoms"],
                             before["spendable_next_block_atoms"] - amount)
            funds, = map(json.loads, run(path, "balance", recipient))
            self.assertEqual(funds["spendable_next_block_atoms"], amount)

    def test_wallet_persistence_never_overwrites_existing_file(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "wallet.pem"
            password = Wallet.generate().address.encode()
            wallet = create_wallet(path, password)
            original = path.read_bytes()
            self.assertTrue(original.startswith(b"MAXSAVE WALLET\x00\x01"))
            self.assertEqual(open_wallet(path, password).address, wallet.address)
            with self.assertRaises(ValueError):
                open_wallet(path, b"wrong")
            with self.assertRaises(FileExistsError):
                create_wallet(path, password)
            self.assertEqual(path.read_bytes(), original)

    def test_wallet_rejects_tampered_data_and_uses_a_fresh_salt(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "wallet.pem"
            password = b"test password"
            key = Ed25519PrivateKey.generate()
            original = encrypt_key(key, password)
            prefix_size = len(b"MAXSAVE WALLET\x00\x01")
            salt_end = prefix_size + 16
            self.assertNotEqual(original[prefix_size:salt_end],
                                encrypt_key(key, password)[prefix_size:salt_end])

            for index in (prefix_size - 1, prefix_size, salt_end, len(original) - 1):
                with self.subTest(byte=index):
                    tampered = bytearray(original)
                    tampered[index] ^= 1
                    path.write_bytes(tampered)
                    with self.assertRaises(ValueError):
                        open_wallet(path, password)

            path.write_bytes(original[:-1])
            with self.assertRaises(ValueError):
                open_wallet(path, password)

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
                before = json.loads(run(path, "balance")[0])
                sent, after = map(json.loads, run(path, "send", recipient, "1"))
                self.assertEqual(sent["confirmed_transfer"]["atoms"], "1")
                self.assertEqual(after["spendable_next_block_atoms"],
                                 before["spendable_next_block_atoms"] - 1)
                self.assertEqual(after["immature_atoms"], before["immature_atoms"] * 2)
                self.assertEqual(json.loads(run(path, "balance")[0]), after)
                released = json.loads(run(path, "mine")[-1])
                self.assertEqual(released["spendable_next_block_atoms"],
                                 after["spendable_next_block_atoms"] + after["immature_atoms"])
                received, = map(json.loads, run(path, "balance", recipient))
                self.assertEqual(received["spendable_next_block_atoms"], 1)
                self.assertEqual(received["height"], 6)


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


    def test_password_change_migrates_legacy_pem_and_preserves_address_and_backup(self):
        with TemporaryDirectory() as directory:
            directory = Path(directory)
            path = directory / "wallet.pem"
            backup = directory / "backup.pem"
            old, new = (Wallet.generate().address for _ in range(2))
            key = Ed25519PrivateKey.generate()
            original = key.private_bytes(
                serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                serialization.BestAvailableEncryption(old.encode()),
            )
            path.write_bytes(original)
            with patch("maxsave.local.getpass", return_value=old):
                address, = run(directory, "wallet-open")
            self.assertEqual(address, Wallet(key).address)
            self.assertEqual(path.read_bytes(), original)
            run(directory, "mine", "--blocks", "4")
            balance = run(directory, "balance")
            backup.write_bytes(original)
            with self.assertRaisesRegex(ValueError, "kata sandi lama"):
                change_wallet_password(path, b"wrong", new.encode())
            self.assertEqual(path.read_bytes(), original)
            with patch("maxsave.local.getpass", side_effect=[old, new, new]):
                self.assertEqual(run(directory, "wallet-password"), [address])
            self.assertTrue(path.read_bytes().startswith(b"MAXSAVE WALLET\x00\x01"))
            self.assertEqual(run(directory, "balance"), balance)
            self.assertEqual(open_wallet(path, new.encode()).address, address)
            self.assertEqual(open_wallet(backup, old.encode()).address, address)
            with self.assertRaises(ValueError):
                open_wallet(path, old.encode())

    def test_failed_key_replace_preserves_wallet_and_default_address(self):
        with TemporaryDirectory() as directory:
            directory = Path(directory)
            path = directory / "wallet.pem"
            old, new = (Wallet.generate().address for _ in range(2))
            with patch("maxsave.local.getpass", return_value=old):
                address, = run(directory, "wallet-create")
            original = path.read_bytes()
            replace = Path.replace

            def fail_wallet_replace(source, destination):
                if destination == path:
                    raise OSError("test replacement failure")
                return replace(source, destination)

            with patch.object(Path, "replace", fail_wallet_replace):
                with self.assertRaises(OSError):
                    change_wallet_password(path, old.encode(), new.encode())
            self.assertEqual(path.read_bytes(), original)
            self.assertEqual(open_wallet(path, old.encode()).address, address)
            self.assertEqual(json.loads(run(directory, "mine")[1])["address"], address)


    def test_failed_direct_transfer_preserves_balance_and_does_not_set_cutoff(self):
        with TemporaryDirectory() as directory:
            path = Path(directory)
            password = Wallet.generate().address
            recipient = Wallet.generate().address
            with patch("maxsave.local.getpass", return_value=password):
                run(path, "wallet-create")
                run(path, "mine", "--blocks", "4")
            store = BlockStore(path / "blocks.sqlite3")
            before = run(path, "balance")
            with closing(sqlite3.connect(store.path)) as connection, connection:
                connection.execute("""
                    CREATE TRIGGER reject_write BEFORE INSERT ON blocks
                    BEGIN SELECT RAISE(ABORT, 'test interruption'); END
                """)
            with patch("maxsave.local.getpass", return_value=password), self.assertRaises(SystemExit):
                run(path, "send", recipient, "1")
            self.assertEqual(run(path, "balance"), before)
            self.assertIsNone(store.reward_cutoff())
            self.assertIsNone(store.pending())
            self.assertEqual(store.restore().tip.height, 4)


if __name__ == "__main__":
    unittest.main()

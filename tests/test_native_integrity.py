import hashlib,io,tempfile,unittest,zipfile
from pathlib import Path
from unittest.mock import patch,MagicMock
from maxsave import online_wallet

class NativeIntegrity(unittest.TestCase):
    def test_existing_executable_does_not_bypass_pinned_archive(self):
        with tempfile.TemporaryDirectory() as folder:
            target=Path(folder)/"maxsave-rx-light"
            target.write_bytes(b"untrusted executable")
            with patch.object(online_wallet,"ROOT",Path(folder)),patch.object(online_wallet,"native_path",return_value=target),patch("platform.machine",return_value="x86_64"),patch("platform.system",return_value="Linux"),patch("urllib.request.urlopen") as download:
                download.return_value.__enter__.return_value.read.return_value=b"invalid archive"
                with self.assertRaisesRegex(RuntimeError,"checksum"):online_wallet.ensure_native()
                self.assertEqual(target.read_bytes(),b"untrusted executable")
                download.assert_called_once()
    def test_pinned_archive_repairs_binary_and_reuses_verified_cache(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);target=root/"maxsave-rx-light"
            buffer=io.BytesIO()
            with zipfile.ZipFile(buffer,"w") as z:z.writestr(target.name,b"known fixture")
            archive=buffer.getvalue()
            digest=hashlib.sha256(archive).hexdigest()
            real=hashlib.sha256
            pinned="828d5336ceb06808fcc20d8dca0e8720a84d05473892993199dc2ebc146a166e"
            def fixture_hash(data):
                if real(data).hexdigest()==digest:
                    result=MagicMock();result.hexdigest.return_value=pinned;return result
                return real(data)
            with patch.object(online_wallet,"ROOT",root),patch.object(online_wallet,"native_path",return_value=target),patch("platform.machine",return_value="x86_64"),patch("platform.system",return_value="Linux"),patch("hashlib.sha256",side_effect=fixture_hash),patch("urllib.request.urlopen") as download:
                download.return_value.__enter__.return_value.read.return_value=archive
                target.write_bytes(b"bad")
                self.assertEqual(online_wallet.ensure_native(),target)
                self.assertEqual(target.read_bytes(),b"known fixture")
                target.write_bytes(b"tampered again")
                self.assertEqual(online_wallet.ensure_native(),target)
                self.assertEqual(target.read_bytes(),b"known fixture")
                download.assert_called_once()

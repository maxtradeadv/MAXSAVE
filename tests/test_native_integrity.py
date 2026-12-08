from contextlib import ExitStack
import hashlib
import io
import json
from pathlib import Path
import tempfile
import unittest
import urllib.error
from unittest.mock import patch
import zipfile

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa

from maxsave import native_release, online_wallet


def engine_zip(binary):
    content = io.BytesIO()
    with zipfile.ZipFile(content, "w") as archive:
        archive.writestr("maxsave-rx-light", binary)
    return content.getvalue()


class NativeIntegrity(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        cls.package = engine_zip(b"signed engine")
        cls.legacy = engine_zip(b"previously verified engine")

    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        self.root = Path(stack.enter_context(tempfile.TemporaryDirectory()))
        self.target = self.root / "checkout" / "maxsave-rx-light"
        self.target.parent.mkdir()
        self.cache = self.target.with_name("maxsave-engine-linux-x64.verified.zip")
        metadata = self.root / "release"
        metadata.mkdir()
        public = self.key.public_key()
        (metadata / "MAXSAVE-RELEASE-PUBLIC.pem").write_bytes(
            public.public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo)
        )
        fingerprint = hashlib.sha256(
            public.public_bytes(serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)
        ).hexdigest()
        digest = hashlib.sha256(self.package).hexdigest()
        self.manifest = metadata / "MAXSAVE-NATIVE-MANIFEST.json"
        self.manifest.write_text(json.dumps({
            "commit": native_release.RELEASE_COMMIT,
            "sha256": {"maxsave-engine-linux-x64.zip": digest},
        }))
        self.signature = self.manifest.with_suffix(".json.sig")
        self._sign()
        stack.enter_context(patch.object(online_wallet, "native_path", return_value=self.target))
        stack.enter_context(patch.object(native_release, "RELEASE_METADATA", metadata))
        stack.enter_context(patch.object(native_release, "RELEASE_KEY_SHA256", fingerprint))
        stack.enter_context(patch.dict(native_release.LEGACY_DIGESTS, {
            "linux-x64": hashlib.sha256(self.legacy).hexdigest(),
        }))
        stack.enter_context(patch.object(Path, "home", return_value=self.root))
        stack.enter_context(patch("platform.machine", return_value="x86_64"))
        stack.enter_context(patch("platform.system", return_value="Linux"))
        self.download = stack.enter_context(patch("urllib.request.urlopen"))

    def _sign(self):
        self.signature.write_bytes(self.key.sign(self.manifest.read_bytes(), padding.PKCS1v15(), hashes.SHA256()))

    def test_existing_executable_does_not_bypass_signed_archive(self):
        self.target.write_bytes(b"untrusted executable")
        self.download.return_value.__enter__.return_value.read.return_value = b"invalid archive"
        with self.assertRaisesRegex(RuntimeError, "checksum"):
            online_wallet.ensure_native()
        self.assertEqual(self.target.read_bytes(), b"untrusted executable")
        self.download.assert_called_once()

    def test_signed_archive_repairs_binary_and_reuses_verified_cache(self):
        self.download.return_value.__enter__.return_value.read.return_value = self.package
        self.target.write_bytes(b"bad")
        self.assertEqual(online_wallet.ensure_native(), self.target)
        self.assertEqual(self.cache.read_bytes(), self.package)
        self.assertEqual(self.target.read_bytes(), b"signed engine")
        self.target.write_bytes(b"tampered again")
        self.assertEqual(online_wallet.ensure_native(), self.target)
        self.assertEqual(self.target.read_bytes(), b"signed engine")
        self.download.assert_called_once()

    def test_offline_upgrade_can_use_previously_pinned_cache(self):
        self.cache.write_bytes(self.legacy)
        self.download.side_effect = urllib.error.URLError("offline")
        self.assertEqual(online_wallet.ensure_native(), self.target)
        self.assertEqual(self.target.read_bytes(), b"previously verified engine")
        self.assertEqual(self.cache.read_bytes(), self.legacy)

    def test_corrupt_download_cannot_trigger_legacy_fallback(self):
        self.cache.write_bytes(self.legacy)
        self.download.return_value.__enter__.return_value.read.return_value = b"corrupt engine"
        with self.assertRaisesRegex(RuntimeError, "checksum"):
            online_wallet.ensure_native()
        self.assertFalse(self.target.exists())

    def test_tampered_manifest_cannot_trigger_legacy_fallback(self):
        self.cache.write_bytes(self.legacy)
        self.signature.write_bytes(b"forged signature")
        with self.assertRaisesRegex(RuntimeError, "Manifest"):
            online_wallet.ensure_native()
        self.assertFalse(self.target.exists())
        self.download.assert_not_called()

    def test_signed_manifest_from_different_commit_is_rejected(self):
        metadata = json.loads(self.manifest.read_bytes())
        metadata["commit"] = "0" * 40
        self.manifest.write_text(json.dumps(metadata))
        self._sign()
        with self.assertRaisesRegex(RuntimeError, "Manifest"):
            online_wallet.ensure_native()
        self.download.assert_not_called()

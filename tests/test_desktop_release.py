import hashlib
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import zipfile

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from desktop import release


class DesktopSigning(unittest.TestCase):
    def test_signed_set_update_and_tampering(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            private = rsa.generate_private_key(public_exponent=65537, key_size=2048)
            key = root / "test.key"
            key.write_bytes(private.private_bytes(serialization.Encoding.PEM,
                serialization.PrivateFormat.PKCS8, serialization.BestAvailableEncryption(b"test")))
            pub = root / "test.pem"
            fmt = serialization.PublicFormat.SubjectPublicKeyInfo
            pub.write_bytes(private.public_key().public_bytes(serialization.Encoding.PEM,fmt))
            pin = hashlib.sha256(private.public_key().public_bytes(serialization.Encoding.DER,fmt)).hexdigest()
            for target, names in release.TARGETS.items():
                with zipfile.ZipFile(root/f"MAXSAVE-{target}.zip","w") as z:
                    for name in names:
                        z.writestr(name,b"fixture")
            with patch.object(release,"KEY",pub), patch.object(release,"PIN",pin), \
                 patch("builtins.input",return_value="SIGN"), patch("getpass.getpass",return_value="test"):
                commit = "a"*40
                release.sign(root,commit,key)
                release.verify(root,commit,"windows-x64")
                with self.assertRaises(ValueError):
                    release.verify(root,"b"*40,"windows-x64")
                with (root/"MAXSAVE-windows-x64.zip").open("ab") as f:
                    f.write(b"tamper")
                with self.assertRaises(ValueError):
                    release.verify(root,commit,"windows-x64")
                (root/"SHA256SUMS").write_bytes(b"tamper")
                with self.assertRaises(InvalidSignature):
                    release.verify(root,commit)

#!/usr/bin/env python3
"""Sign and verify native release manifests offline with an operator-managed RSA key."""
import argparse
import hashlib
import json
from pathlib import Path
import re

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa

PLATFORMS = ("linux-x64", "macos-x64", "windows-x64")
MANIFEST_NAME = "MAXSAVE-NATIVE-MANIFEST.json"
SIGNATURE_NAME = MANIFEST_NAME + ".sig"


def archive_name(platform):
    return "maxsave-engine-" + platform + ".zip"


def digest(path):
    checksum = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(65536), b""):
            checksum.update(chunk)
    return checksum.hexdigest()


def sign(directory, commit, key_path):
    key = serialization.load_pem_private_key(key_path.read_bytes(), password=None)
    if not isinstance(key, rsa.RSAPrivateKey) or key.key_size < 2048:
        raise ValueError("expected an RSA private key of at least 2048 bits")
    archives = {archive_name(platform): digest(directory / archive_name(platform))
                for platform in PLATFORMS}
    manifest = json.dumps({"commit": commit, "sha256": archives},
                          sort_keys=True, indent=2).encode("ascii") + b"\n"
    signature = key.sign(manifest, padding.PKCS1v15(), hashes.SHA256())
    # Exclusive creation prevents silently re-signing an existing release.
    created = []
    try:
        for name, data in ((SIGNATURE_NAME, signature), (MANIFEST_NAME, manifest)):
            path = directory / name
            with path.open("xb") as stream:
                created.append(path)
                stream.write(data)
    except OSError:
        for path in created:
            path.unlink()
        raise


def verify(directory, commit, key_path, platform):
    key = serialization.load_pem_public_key(key_path.read_bytes())
    if not isinstance(key, rsa.RSAPublicKey) or key.key_size < 2048:
        raise ValueError("expected a trusted RSA public key of at least 2048 bits")
    with (directory / MANIFEST_NAME).open("rb") as stream:
        manifest = stream.read(4097)
    if len(manifest) > 4096:
        raise ValueError("native release manifest is too large")
    signature_size = (key.key_size + 7) // 8
    with (directory / SIGNATURE_NAME).open("rb") as stream:
        signature = stream.read(signature_size + 1)
    if len(signature) != signature_size:
        raise ValueError("invalid native release signature length")
    try:
        key.verify(signature, manifest, padding.PKCS1v15(), hashes.SHA256())
    except InvalidSignature as exc:
        raise ValueError("native release manifest signature failed") from exc
    metadata = json.loads(manifest)
    if metadata.get("commit") != commit:
        raise ValueError("native release commit does not match")
    filename = archive_name(platform)
    if digest(directory / filename) != metadata["sha256"].get(filename):
        raise ValueError(filename + " checksum does not match")
    print(filename + ": OK")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    for command in ("sign", "verify"):
        options = commands.add_parser(command)
        options.add_argument("commit", help="Expected full Git commit ID")
        options.add_argument("directory", type=Path)
        options.add_argument("key", type=Path, help="Private PEM for signing or trusted public PEM for verification")
        if command == "verify":
            options.add_argument("platform", choices=PLATFORMS)
    args = parser.parse_args()
    if not re.fullmatch(r"(?:[0-9a-f]{40}|[0-9a-f]{64})", args.commit):
        parser.error("expected a full lowercase Git commit ID")
    try:
        if args.command == "sign":
            sign(args.directory, args.commit, args.key)
        else:
            verify(args.directory, args.commit, args.key, args.platform)
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
        parser.exit(1, "Error: " + str(exc) + "\n")


if __name__ == "__main__":
    main()

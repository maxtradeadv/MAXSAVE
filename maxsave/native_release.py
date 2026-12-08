"""Install a pinned native engine after authenticating the official release manifest."""

import hashlib
import io
import json
import os
from pathlib import Path
import platform
import re
import tempfile
import urllib.error
import urllib.request
import zipfile

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa

RELEASE_COMMIT = "2e949b863f5611b224f6b978e07b2d82463a47f7"
RELEASE_KEY_SHA256 = "4796d5e8335f0b4216ce6f3d956ae734ac44731c67cf7e3b85dc36e4a4bd7731"
RELEASE_METADATA = Path(__file__).with_name("native-release")
PLATFORMS = {"Darwin": "macos-x64", "Linux": "linux-x64", "Windows": "windows-x64"}
# Keep previously verified Offline installations usable during the upgrade.
LEGACY_DIGESTS = {
    "macos-x64": "7de89364fe3df3ab708f67709d715d085628a70115200662944c446704bf91ee",
    "linux-x64": "828d5336ceb06808fcc20d8dca0e8720a84d05473892993199dc2ebc146a166e",
    "windows-x64": "b0527d5c38d7267e1cc8c2f6ea924d786f2c652f3c94cac58becd28b11d3272e",
}
ARCHIVE_LIMIT = 2_000_000
ENGINE_LIMIT = 5_000_000


def signed_digest(filename):
    try:
        key = serialization.load_pem_public_key(
            (RELEASE_METADATA / "MAXSAVE-RELEASE-PUBLIC.pem").read_bytes()
        )
        if not isinstance(key, rsa.RSAPublicKey) or key.key_size < 2048:
            raise ValueError("invalid release key")
        der = key.public_bytes(serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)
        if hashlib.sha256(der).hexdigest() != RELEASE_KEY_SHA256:
            raise ValueError("unexpected release key")
        manifest_path = RELEASE_METADATA / "MAXSAVE-NATIVE-MANIFEST.json"
        manifest = manifest_path.read_bytes()
        signature = manifest_path.with_suffix(".json.sig").read_bytes()
        key.verify(signature, manifest, padding.PKCS1v15(), hashes.SHA256())
        metadata = json.loads(manifest)
        digest = metadata["sha256"][filename]
        if metadata["commit"] != RELEASE_COMMIT or not re.fullmatch(r"[0-9a-f]{64}", digest):
            raise ValueError("unexpected release manifest")
        return digest
    except (InvalidSignature, KeyError, OSError, TypeError, ValueError) as error:
        raise RuntimeError("Manifest rilis engine MAXSAVE gagal diverifikasi.") from error


def matches_archive(data, digest):
    return len(data) <= ARCHIVE_LIMIT and hashlib.sha256(data).hexdigest() == digest


def find_archive(paths, digest):
    for path in paths:
        try:
            if path.is_symlink() or not path.is_file():
                continue
            with path.open("rb") as handle:
                data = handle.read(ARCHIVE_LIMIT + 1)
            if matches_archive(data, digest):
                return data
        except OSError:
            continue
    return None


def save_file(path, data, *, executable=False):
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as handle:
            temporary = Path(handle.name)
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        if executable and os.name != "nt":
            temporary.chmod(0o700)
        os.replace(temporary, path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def download_archive(filename, digest, legacy):
    url = f"https://github.com/maxtradeadv/MAXSAVE/releases/download/miner-{RELEASE_COMMIT[:12]}/{filename}"
    print("Mengunduh engine MAXSAVE...", flush=True)
    try:
        with urllib.request.urlopen(url, timeout=5 if legacy is not None else 60) as response:
            data = response.read(ARCHIVE_LIMIT + 1)
    except OSError as error:
        # Missing or forbidden releases must not quietly downgrade to the old build.
        unavailable = not isinstance(error, urllib.error.HTTPError) or error.code in (408, 429, 500, 502, 503, 504)
        if legacy is not None and unavailable:
            print("Menggunakan paket engine MAXSAVE lokal terverifikasi.", flush=True)
            return legacy
        raise RuntimeError(
            "Engine tidak dapat diunduh. Simpan ZIP resmi di Downloads atau cache checkout."
        ) from error
    if not matches_archive(data, digest):
        raise RuntimeError("Paket engine MAXSAVE gagal verifikasi checksum.")
    return data


def install_native(target):
    if platform.machine().lower() not in ("x86_64", "amd64"):
        raise RuntimeError("Paket MAXSAVE untuk arsitektur ini belum tersedia.")
    variant = PLATFORMS.get(platform.system())
    if variant is None:
        raise RuntimeError("Sistem operasi belum didukung.")

    filename = f"maxsave-engine-{variant}.zip"
    digest = signed_digest(filename)
    legacy_digest = LEGACY_DIGESTS[variant]
    cached = target.with_name(f"maxsave-engine-{variant}.verified.zip")
    home = Path.home()
    download = home / "Downloads" / filename
    cache_base = home / ".cache" / "maxsave" / "native"
    shared = cache_base / digest / cached.name
    data = find_archive((cached, shared, download), digest)
    if data is None:
        legacy = find_archive((cached, cache_base / legacy_digest / cached.name, download), legacy_digest)
        data = download_archive(filename, digest, legacy)
    else:
        print("Menggunakan paket engine MAXSAVE lokal terverifikasi.", flush=True)

    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        item = archive.getinfo(target.name)
        if item.file_size > ENGINE_LIMIT:
            raise RuntimeError("Ukuran engine tidak valid.")
        binary = archive.read(item)

    # Cache older packages by their own hash, separately from the signed upgrade.
    selected_digest = hashlib.sha256(data).hexdigest()
    if selected_digest == digest and find_archive((cached,), digest) is None:
        save_file(cached, data)
    selected_cache = cache_base / selected_digest / cached.name
    try:
        if find_archive((selected_cache,), selected_digest) is None:
            save_file(selected_cache, data)
    except OSError:
        print("Cache engine bersama tidak tersedia; menggunakan paket lokal.", flush=True)

    if target.is_file() and not target.is_symlink():
        with target.open("rb") as handle:
            existing = handle.read(ENGINE_LIMIT + 1)
        if existing == binary:
            if os.name != "nt":
                target.chmod(0o700)
            return target
    # An existing executable alone is not proof that it came from this archive.
    save_file(target, binary, executable=True)
    return target

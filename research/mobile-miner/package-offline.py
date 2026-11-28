"""Stamp the mobile service worker with the packaged asset revision."""
from base64 import b64encode
from hashlib import sha256
import json
from pathlib import Path
import sys

directory = Path(sys.argv[1])
revision = sha256()
integrity = {}
for asset in sorted(directory.iterdir()):
    if asset.is_file() and asset.name != "offline-sw.js":
        revision.update(asset.name.encode("utf-8") + b"\0")
        digest = sha256(asset.read_bytes()).digest()
        revision.update(digest)
        integrity[asset.name] = "sha256-" + b64encode(digest).decode("ascii")
template = Path(__file__).with_name("offline-sw.js").read_text(encoding="utf-8")
(directory / "offline-sw.js").write_text(
    template.replace("__MAXSAVE_ASSET_REVISION__", revision.hexdigest())
            .replace("__MAXSAVE_ASSET_INTEGRITY__", json.dumps(integrity, sort_keys=True)),
    encoding="utf-8",
)

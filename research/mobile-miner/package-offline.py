"""Stamp the mobile service worker with the packaged asset revision."""
from base64 import b64encode
from hashlib import sha256
import json
from pathlib import Path
import sys

directory = Path(sys.argv[1])
snapshot = Path(__file__).resolve().parents[2] / "maxsave" / "mining-checkpoint-v1.json"
(directory / snapshot.name).write_bytes(snapshot.read_bytes())
worker_assets = ("proof-worker.js", "mobile-probe.js", "mobile-probe.wasm")
proof_inputs = worker_assets + ("proof-worker-client.mjs", "header-chain.mjs", "ledger.mjs",
                                "emission.mjs", "proof-cache.mjs", "online-wallet-policy.mjs")
proof_digests = {name: sha256((directory / name).read_bytes()).digest() for name in proof_inputs}
proof_revision = sha256(b"maxsave-mobile-proof-revision-v1\0")
for digest in proof_digests.values():
    proof_revision.update(digest)
worker_digests = json.dumps({name: proof_digests[name].hex() for name in worker_assets})
(directory / "proof-revision.mjs").write_text(
    f'export const PROOF_REVISION = "{proof_revision.hexdigest()}";\n'
    f"export const PROOF_WORKER_DIGESTS = {worker_digests};\n", encoding="utf-8",
)
template = Path(__file__).with_name("offline-sw.js").read_text(encoding="utf-8")
if "--cache-release" in sys.argv[2:]:
    template = template.replace("const ASSETS = [", "const ASSETS = [\n \"mining-checkpoint-v1.json\",")
if (directory/"rtc-audit.mjs").is_file():
    template = template.replace("const ASSETS = [", 'const ASSETS = [\n "rtc-audit.mjs",')
revision = sha256(template.encode("utf-8"))
integrity = {}
for asset in sorted(directory.rglob("*")):
    if asset.is_file() and asset.name != "offline-sw.js":
        name = asset.relative_to(directory).as_posix()
        revision.update(name.encode("utf-8") + b"\0")
        digest = sha256(asset.read_bytes()).digest()
        revision.update(digest)
        integrity[name] = "sha256-" + b64encode(digest).decode("ascii")
(directory / "offline-sw.js").write_text(
    template.replace("__MAXSAVE_ASSET_REVISION__", revision.hexdigest())
            .replace("__MAXSAVE_ASSET_INTEGRITY__", json.dumps(integrity, sort_keys=True)),
    encoding="utf-8",
)

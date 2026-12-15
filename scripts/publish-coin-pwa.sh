#!/usr/bin/env bash
set -euo pipefail
umask 077

work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT

wrangler() {
  npx --yes wrangler@4.166.0 "$@"
}

active_version() {
  wrangler deployments status --name coin --json | jq -er '
    .versions | if length == 1 and .[0].percentage == 100
                then .[0].version_id
                else error("Coin must have one active version") end'
}

test -n "$CLOUDFLARE_API_TOKEN"
test -n "$CLOUDFLARE_ACCOUNT_ID"
jq -e '.name == "coin" and .assets.directory == "./pwa" and .assets.binding == "ASSETS" and
       .assets.run_worker_first == ["/api/*", "/v1/*", "/telemetry/*"]' wrangler.jsonc > /dev/null
before=$(active_version)
wrangler versions view "$before" --name coin --json > "$work/current.json"

# Upload creates a candidate version. It does not direct traffic or run a Durable Object migration.
WRANGLER_OUTPUT_FILE_PATH="$work/upload.jsonl" wrangler versions upload --name coin --keep-vars
candidate=$(jq -ser '[.[] | select(.type == "version-upload")][-1].version_id' "$work/upload.jsonl")
wrangler versions view "$candidate" --name coin --json > "$work/candidate.json"

python - "$work/current.json" "$work/candidate.json" <<'PY'
import json
from pathlib import Path
import sys


def read_resources(filename):
    resources = json.loads(Path(filename).read_text())["resources"]
    bindings = []
    for binding in resources["bindings"]:
        # The asset collection can change. Keep its binding name and type.
        if binding["type"] == "assets":
            binding = {"type": "assets", "name": binding["name"]}
        bindings.append(binding)
    resources["bindings"] = sorted(bindings, key=lambda binding: binding["name"])
    resources.pop("assets", None)
    return resources


current, candidate = map(read_resources, sys.argv[1:])
differences = sorted(key for key in current.keys() | candidate.keys() if current.get(key) != candidate.get(key))
if not current["script"].get("etag") or differences:
    print("::error::Coin PWA release needs identical Worker resources. Check: " + ", ".join(differences or ["script ETag"]))
    raise SystemExit(1)
print("Coin PWA release verified identical Worker code and non-asset resources")
PY

test "$(git rev-parse HEAD)" = "$(git ls-remote origin refs/heads/main | cut -f1)"
test "$(active_version)" = "$before"
wrangler versions deploy "$candidate@100%" --name coin --yes --message "Coin PWA assets $(git rev-parse --short HEAD)"

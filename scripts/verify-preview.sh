#!/bin/sh
# Verify the signed package for the requested full commit using a trusted key.
set -eu
if [ "$#" -ne 3 ]; then
    echo "Usage: $0 FULL_COMMIT PACKAGE_DIRECTORY TRUSTED_RELEASE_PUBLIC_KEY" >&2
    exit 2
fi
commit=$1
directory=$2
case "$commit" in
    ''|*[!0-9a-f]*)
        echo "Expected a full lowercase commit ID" >&2
        exit 2
        ;;
esac
if [ "${#commit}" -ne 40 ] && [ "${#commit}" -ne 64 ]; then
    echo "Expected a full commit ID" >&2
    exit 2
fi
manifest=$(mktemp)
trap 'rm -f "$manifest"' EXIT
cp "$directory/SHA256SUMS" "$manifest"
openssl dgst -sha256 -verify "$3" -signature "$directory/SHA256SUMS.sig" "$manifest"
artifact="maxsave-$commit.tar.gz"
actual=$(cd "$directory" && shasum -a 256 "$artifact")
expected=$(cat "$manifest")
if [ "$actual" != "$expected" ]; then
    echo "Archive checksum or requested commit does not match the signed manifest" >&2
    exit 1
fi
printf '%s: OK\n' "$artifact"

#!/bin/sh
# Produce deterministic source bytes and SHA-256 manifest from a commit.
set -eu
if [ "$#" -lt 2 ] || [ "$#" -gt 3 ]; then
    echo "Usage: $0 COMMIT NEW_OUTPUT_DIRECTORY [RELEASE_PRIVATE_KEY]" >&2
    exit 2
fi
commit=$(git rev-parse --verify "$1^{commit}")
directory=$2
mkdir "$directory"
artifact="maxsave-$commit.tar.gz"
git archive --format=tar --prefix=maxsave/ --output="$directory/source.tar" "$commit"
gzip -n -c "$directory/source.tar" >"$directory/$artifact"
rm "$directory/source.tar"
(
    cd "$directory"
    shasum -a 256 "$artifact" > SHA256SUMS
)

if [ "$#" -eq 3 ]; then
    signature="$directory/SHA256SUMS.sig"
    trap 'rm -f "$signature.tmp"' EXIT
    openssl dgst -sha256 -sign "$3" -out "$signature.tmp" "$directory/SHA256SUMS"
    mv "$signature.tmp" "$signature"
fi

#!/bin/sh
# Produce deterministic source bytes and unsigned SHA-256 manifest from a commit.
set -eu
if [ "$#" -ne 2 ]; then
    echo "Usage: $0 COMMIT NEW_OUTPUT_DIRECTORY" >&2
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

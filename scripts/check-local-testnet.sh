#!/usr/bin/env sh
# Run from any directory after installing requirements-local.txt.
set -eu
cd "$(dirname "$0")/.."
python=${PYTHON:-python3}
if [ "$("$python" -c 'import os; print(os.name)')" != posix ]; then
    echo "The full local testnet checks require POSIX subprocesses." >&2
    exit 1
fi
"$python" -B -m unittest discover -s tests -v
"$python" -B -m unittest discover -s research/reward-simulation -v
"$python" -B -m unittest discover -s research/pow-benchmark -v
"$python" -B -m maxsave.miner
"$python" -B -m maxsave.wallet
"$python" -B -m maxsave.testnet
"$python" -B -m maxsave.testnet_benchmark --blocks 100 --rounds 3 --offline-blocks 25 --signed

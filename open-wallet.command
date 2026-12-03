#!/bin/sh

cd -- "$(dirname "$0")" || exit 1
if [ ! -x .venv/bin/python ]; then
    printf '%s\n' 'MAXSAVE membutuhkan .venv. Selesaikan instalasi Python terlebih dahulu.' >&2
    exit 1
fi

exec .venv/bin/python -m maxsave.wallet_ui --open-browser "$@"

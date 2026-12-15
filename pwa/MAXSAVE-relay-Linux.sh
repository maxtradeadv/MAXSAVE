#!/bin/bash
set -eu
umask 077
if [ ! -f scripts/community-relay.py ]; then cd "$HOME/MAXSAVE"; fi
exec .venv/bin/python -B scripts/community-relay.py

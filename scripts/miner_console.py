"""Interactive desktop log formatting. Redirected field logs keep their wire format."""
from datetime import datetime
import json
import os
import sys


def line(kind, message):
    stamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S.%f")[:-3]
    label = kind.ljust(5)
    if ("NO_COLOR" not in os.environ and os.getenv("TERM") != "dumb"
            and (os.name != "nt" or "WT_SESSION" in os.environ)):
        code = {"net": "97;44", "miner": "97;45", "cpu": "30;42"}[kind]
        label = f"\033[{code}m{label}\033[0m"
    print(f"[{stamp}] {label} {message}", flush=True)


def tagged(*args, **kwargs):
    if len(args) == 1 and isinstance(args[0], str) and sys.stdout.isatty() and "file" not in kwargs:
        tag, _, message = args[0].partition(" ")
        if tag in ("[net]", "[cpu]"):
            return line(tag[1:-1], message)
        if tag == "[profil]":
            summary, _, details = message.partition(" · hash ")
            line("miner", "profil · " + summary)
            if details:
                line("miner", "hash " + details)
            return
    print(*args, **kwargs)


def metric(event):
    if not sys.stdout.isatty():
        print("[mesh] " + json.dumps(event), flush=True)
    elif "profile_s" in event:
        # Timing emits the same window as a readable miner line.
        return
    elif "first_batch_s" in event:
        target = "tercapai" if event["within_60s"] else "terlewati"
        line("miner", f"batch pertama · {event['first_batch_s']:.3f}s · target 60s {target}")
    elif "state" in event:
        text = (f"mesh {event['state']} · peer {event['verified']} · cocok {event['matching']}"
                f" · grup {event['groups']}")
        for field, title in (("first_alignment_s", "sinkron awal"), ("recovery_s", "pulih")):
            if field in event:
                text += f" · {title} {event[field]:.3f}s"
        line("net", text)
    elif "trial_id" in event:
        journal = "tersedia" if event["journal_present"] else "baru"
        line("miner", f"trial {event['trial_id']} · jurnal {journal}")
    elif "release_sources" in event:
        line("net", f"sumber checkpoint · {event['release_sources']}")
    else:
        line("net", "mesh · " + json.dumps(event))

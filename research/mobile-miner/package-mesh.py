"""Assemble an independent static dashboard from trusted local build artifacts."""
import argparse
import json
from pathlib import Path
import re
from shutil import copyfile
import subprocess
import sys
from urllib.parse import urlsplit

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]


def origin(value):
    u = urlsplit(value)
    if (not re.fullmatch(r"https://[a-z0-9.-]+(:[0-9]{1,5})?", value)
            or not u.hostname or u.port == 0 or len(u.hostname)>253
            or any(not re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", label)
                   for label in u.hostname.split("."))
            or u.hostname.endswith((".workers.dev", ".github.io", ".githubusercontent.com"))):
        raise argparse.ArgumentTypeError("supply a dedicated HTTPS origin without path")
    return "https://"+u.hostname+(":"+str(u.port) if u.port not in (None,443) else "")


def replace(path, old, new):
    source = path.read_text(encoding="utf8")
    if old not in source:
        raise ValueError("unexpected package template "+path.name)
    path.write_text(source.replace(old,new), encoding="utf8")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--compiled", required=True, type=Path)
    p.add_argument("--output", required=True, type=Path)
    p.add_argument("--gateway", action="append", required=True, type=origin)
    p.add_argument("--operator", action="append", default=[], help="one local label per gateway in order")
    p.add_argument("--telemetry", action="append", default=[], type=origin)
    p.add_argument("--session-mib", type=int, default=64)
    p.add_argument("--rtc-audit", action="store_true")
    a = p.parse_args()
    if a.operator and (len(a.gateway)<2 or len(a.gateway)!=len(a.operator)
                       or any(not re.fullmatch("[a-z0-9_-]{1,40}",v) for v in a.operator)):
        p.error("supply one operator label per gateway with at least two gateways")
    for values in (a.gateway,a.telemetry):
        if len(set(values)) != len(values) or len(values)>4:
            p.error("use at most four distinct origins per service")
    if not 4 <= a.session_mib <= 4096:
        p.error("session payload limit must be 4..4096 MiB")
    out = a.output
    out.mkdir(parents=True,exist_ok=False)
    (out/"monitor").mkdir()
    for name in ("mobile-probe.js","mobile-probe.wasm","online-wallet-policy.mjs",
                 "RandomX-LICENSE","SoftFloat-LICENSE","icon-180.png"):
        copyfile(a.compiled/name,out/name)
    for name in ("coin.png","icon-192.png","icon-512.png"):
        copyfile(ROOT/"pwa"/name,out/name)
    for name in ("browser.css","offline-register.js","manifest.webmanifest","proof-worker.js",
                 "monitor/index.html","monitor/manifest.webmanifest","monitor/monitor.css",
                 "monitor/public-monitor.mjs"):
        copyfile(HERE/name,out/name)
    for name in ("header-chain","ledger","emission","online-miner","block-cache","worker-policy",
                 "parallel-replay","gateways","proof-cache","chainstate-cache","proof-worker-client",
                 "public-device-local","public-telemetry-mobile","public-monitor-model"):
        copyfile(HERE/(name+".mjs"),out/(name+".mjs"))
    copyfile(HERE/"dashboard.html",out/"index.html")
    copyfile(HERE/"mobile-headers",out/"_headers")
    origins = " ".join(sorted(set(a.gateway+a.telemetry)))
    replace(out/"_headers","https://coin.maxsave.workers.dev",origins)
    replace(out/"gateways.mjs","GATEWAY_OPERATORS = []","GATEWAY_OPERATORS = "+json.dumps(a.operator))
    gateways = json.dumps([u+"/api/v2/" for u in a.gateway])
    replace(out/"gateways.mjs",'GATEWAY_BASES = ["/api/v2/"]',"GATEWAY_BASES = "+gateways)
    replace(out/"public-telemetry-mobile.mjs",'MONITOR_ROUTES = ["/backup/api/v2/"]',"MONITOR_ROUTES = "+gateways)
    replace(out/"public-telemetry-mobile.mjs",'TELEMETRY_ROUTES = ["/telemetry/v1"]',
            "TELEMETRY_ROUTES = "+json.dumps([u+"/telemetry/v1" for u in a.telemetry]))
    replace(out/"online-miner.mjs","const SESSION_BYTES = 0;",f"const SESSION_BYTES = {a.session_mib*1048576};")
    replace(out/"online-miner.mjs"," Buka https://mobile.maxsave.workers.dev.","")
    if a.rtc_audit:
        copyfile(HERE/"rtc-audit.mjs",out/"rtc-audit.mjs")
        replace(out/"online-miner.mjs","const createAudit = null;",
                'import {manualAudit as createAudit} from "./rtc-audit.mjs";')
    subprocess.run([sys.executable,str(HERE/"package-offline.py"),str(out),"--cache-release"],check=True)


if __name__ == "__main__":
    main()

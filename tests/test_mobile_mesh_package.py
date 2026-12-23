import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


class MobileMesh(unittest.TestCase):
    def test_standalone(self):
        script = Path(__file__).resolve().parents[1]/"research/mobile-miner/package-mesh.py"
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for name in ("mobile-probe.js", "mobile-probe.wasm", "online-wallet-policy.mjs",
                         "RandomX-LICENSE", "SoftFloat-LICENSE", "icon-180.png", "private.txt"):
                (root/name).write_bytes(b"fixture")
            out = root/"site"
            cmd = [sys.executable, str(script), "--compiled", tmp, "--output", str(out), "--gateway"]
            for bad in ("http://a.example", "https://a.example/path", "https://a.workers.dev.",
                        "https://a.example *", "https://a.example:99999"):
                self.assertNotEqual(subprocess.run(cmd+[bad], capture_output=True).returncode, 0)
                self.assertFalse(out.exists())
            pair = cmd+["https://a.example", "--gateway", "https://b.example"]
            for bad in (pair+["--operator","a"],cmd+["https://a.example","--gateway","https://a.example:443"]):
                self.assertNotEqual(subprocess.run(bad,capture_output=True).returncode,0)
            subprocess.run(pair+["--operator","a","--operator","b"], check=True)
            if shutil.which("node"):
                # Exercise the generated module, with no public network or DNS.
                subprocess.run(["node", "--input-type=module", "-e", """
                    import assert from "node:assert/strict";
                    import {GATEWAY_BASES,createGatewayClient} from "./gateways.mjs";
                    const calls=[];
                    globalThis.fetch=async url=>{
                      calls.push(url);
                      if(!url.startsWith("https://b.example/"))throw new TypeError("offline");
                      return Response.json(
                        url.endsWith("status")?{genesis:"mesh",database_ok:true,emission_version:4}:{blocks:[]});
                    };
                    const saved=new Map();
                    const start=()=>createGatewayClient(GATEWAY_BASES,{
                      health:{getItem:k=>saved.get(k),setItem:(k,v)=>saved.set(k,v)},
                      genesis:()=>"mesh",cursor:()=>0,signal:new AbortController().signal,
                      check(){},sleep:assert.fail,onRetry:assert.fail,onSwitch(){}
                    });
                    const client=start();
                    await client.api("blocks");
                    client.synced();
                    assert.deepEqual(calls,["https://a.example/api/v2/status",
                      "https://b.example/api/v2/status","https://b.example/api/v2/blocks?after=0"]);
                    calls.length=0;
                    const reopened=start();
                    await reopened.resumeRelay();
                    await reopened.api("blocks");
                    assert.deepEqual(calls,["https://b.example/api/v2/status",
                      "https://b.example/api/v2/blocks?after=0"]);
                """], cwd=out, check=True, timeout=15)
            self.assertFalse((out/"private.txt").exists())
            headers = (out/"_headers").read_text()
            self.assertNotIn("workers.dev", headers)
            self.assertIn("https://a.example https://b.example", headers)
            self.assertIn("TELEMETRY_ROUTES = []", (out/"public-telemetry-mobile.mjs").read_text())
            self.assertIn('const ASSETS = [\n "mining-checkpoint-v1.json"', (out/"offline-sw.js").read_text())
            self.assertIn("SESSION_BYTES = 67108864", (out/"online-miner.mjs").read_text())
            self.assertFalse((out/"rtc-audit.mjs").exists())
            rtc = root/"audit"
            subprocess.run(cmd+["https://a.example", "--rtc-audit", "--output", str(rtc)], check=True)
            self.assertTrue((rtc/"rtc-audit.mjs").exists())
            self.assertIn("manualAudit as createAudit", (rtc/"online-miner.mjs").read_text())
            self.assertIn('const ASSETS = [\n "rtc-audit.mjs"', (rtc/"offline-sw.js").read_text())

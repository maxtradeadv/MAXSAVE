#!/usr/bin/env python3
"""Expose the authenticated MAXSAVE backup relay routes from the iMac."""
import argparse
from hmac import compare_digest
from http.client import HTTPConnection, HTTPException
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import math
import os
from pathlib import Path
import plistlib
import re
import secrets
import socket
import subprocess
import sys
from tempfile import NamedTemporaryFile
import time
from threading import BoundedSemaphore, Lock
from urllib.parse import urlsplit, parse_qs
import sqlite3
import hashlib
import hmac

GENESIS = "c481fc8b33c7afc45acb8c5d740a81789a69b7895309283aa5145328eef5d389"
UPSTREAM_PORT = 18444
PORT = 18448
TLS_PORT = 8443
LABEL = "org.maxsave.mobile-relay-bridge"
DATA = Path.home() / ".maxsave-mobile-relay-bridge"
TAILSCALE = "/Applications/Tailscale.app/Contents/MacOS/Tailscale"
ROUTE = re.compile(r"/api/v2/(status|blocks|mempool|branch|block|monitor-stats|monitor-history|peers)")
CURSOR = re.compile(r"after=[0-9]{1,15}")
BRANCH_QUERY = re.compile(r"id=[0-9a-f]{64}(?:&id=[0-9a-f]{64}){0,11}")
BLOCK_QUERY = re.compile(r"id=[0-9a-f]{64}")
TOKEN = re.compile(r"[0-9a-f]{64}")
MAX_BODY = 90_000
MAX_RESPONSE = 800_000


def relay_request(method, path, body, upstream_port, authorization=None, *, timeout=8):
    connection = HTTPConnection("127.0.0.1", upstream_port, timeout=timeout)
    try:
        headers = {"Content-Type": "application/json"} if body is not None else {}
        if authorization is not None:
            headers["Authorization"] = "Bearer " + authorization
        connection.request(method, path, body=body, headers=headers)
        response = connection.getresponse()
        data = response.read(MAX_RESPONSE + 1)
        if not 200 <= response.status <= 599 or len(data) > MAX_RESPONSE:
            raise ValueError("Respons relay lokal tidak valid.")
        return response.status, data
    finally:
        connection.close()


# Separate display-only database. Never import or touch the blockchain journal.
PUBLIC_ORIGIN = "https://mobile.maxsave.workers.dev"
PUBLIC_PATH = re.compile(r"/telemetry/v1/(descriptor|challenge|submit|snapshot|reports|history)")
PUBLIC_FIELDS = {"schema","genesis","identity","timestamp","rate_milli_hs","device","source","ledger_authority"}
PUBLIC_DEVICES = {"iMac","MacBook","macOS","Windows","Linux","Android","iPhone","iPad","iOS","Other","Desktop"}
PUBLIC_TTL = 72*3600
PUBLIC_CAPACITY = 20000

def public_json(value):
    return json.dumps(value,sort_keys=True,separators=(",",":"),ensure_ascii=True,allow_nan=False).encode("ascii")

class LocalPublicTelemetry:
    def __init__(self, directory, relay_secret):
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
        self.path = directory / "public-telemetry.sqlite3"
        self.lock = Lock()
        # Domain separation; never expose or reuse the internal bearer itself.
        self.secret = hmac.digest(bytes.fromhex(relay_secret),b"MSV-local-telemetry-gate-v1","sha256")
        self.key = Ed25519PrivateKey.from_private_bytes(hmac.digest(bytes.fromhex(relay_secret),b"MSV-local-telemetry-descriptor-v1","sha256"))
        self.snapshot = None
        self.last_prune = None
        with self.connection() as db:
            db.execute("PRAGMA journal_mode=WAL").fetchone()
            db.execute("CREATE TABLE IF NOT EXISTS samples(identity TEXT NOT NULL,wallet TEXT NOT NULL,hour INTEGER NOT NULL,stamp INTEGER NOT NULL,rate INTEGER NOT NULL,envelope BLOB NOT NULL,PRIMARY KEY(identity,wallet,hour)) WITHOUT ROWID")
            db.execute("CREATE INDEX IF NOT EXISTS samples_hour ON samples(hour)")
            db.execute("CREATE TABLE IF NOT EXISTS latest(identity TEXT PRIMARY KEY,wallet TEXT NOT NULL,hour INTEGER NOT NULL,stamp INTEGER NOT NULL,rate INTEGER NOT NULL,envelope BLOB NOT NULL) WITHOUT ROWID")
            db.execute("CREATE INDEX IF NOT EXISTS latest_hour ON latest(hour)")
            db.execute("CREATE INDEX IF NOT EXISTS latest_wallet ON latest(wallet,identity)")
            db.commit()

    def connection(self):
        from contextlib import contextmanager
        @contextmanager
        def opened():
            db=sqlite3.connect(str(self.path),timeout=1)
            try:
                with db:yield db
            finally:db.close()
        return opened()

    def verify(self,envelope,now):
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
        from cryptography.exceptions import InvalidSignature
        try:
            if not isinstance(envelope,dict) or set(envelope)!={"report","signature"}:return False
            r=envelope["report"];sig=envelope["signature"]
            if not isinstance(r,dict) or type(r.get("schema")) is not int or r["schema"] not in (1,2):return False
            if set(r)!=PUBLIC_FIELDS|({"wallet"} if r["schema"]==2 else set()):return False
            if not TOKEN.fullmatch(r["identity"]) or (r["schema"]==2 and not TOKEN.fullmatch(r["wallet"])):return False
            if r["genesis"]!=GENESIS or r["source"]!="miner-reported" or r["ledger_authority"] is not False or r["device"] not in PUBLIC_DEVICES:return False
            if type(r["timestamp"]) is not int or abs(r["timestamp"]-now)>300 or r["timestamp"]//3600>now//3600:return False
            if type(r["rate_milli_hs"]) is not int or not 0<=r["rate_milli_hs"]<=10**15 or not re.fullmatch("[0-9a-f]{128}",sig):return False
            Ed25519PublicKey.from_public_bytes(bytes.fromhex(r["identity"])).verify(bytes.fromhex(sig),b"MAXSAVE/public-telemetry/v1\x00"+public_json(r))
            return True
        except (ValueError,TypeError,KeyError,InvalidSignature):return False

    def challenge(self,raw,epoch):
        message=f"MAXSAVE/telemetry-admission/v1:{epoch}:10:{hashlib.sha256(raw).hexdigest()}".encode("ascii")
        return {"epoch":epoch,"bits":10,"tag":hmac.digest(self.secret,message,"sha256").hex()}

    def prune(self,db,hour):
        if self.last_prune==hour:return
        db.execute("DELETE FROM samples WHERE hour<?",(hour-71,))
        db.execute("DELETE FROM latest WHERE hour<?",(hour-71,))
        # Only mark successful pruning after transaction commit by callers.

    def handle(self,method,url,raw,now):
        route=PUBLIC_PATH.fullmatch(url.path)
        if not route or url.scheme or url.netloc or url.fragment:return 404,{"error":"Not found"}
        op=route[1];hour=now//3600
        if op=="descriptor" and method=="GET" and not url.query:
            d={"schema":1,"genesis":GENESIS,"origin":PUBLIC_ORIGIN,"relay_key":self.key.public_key().public_bytes_raw().hex(),"shard":0,"shard_count":1,"issued":now,"expires":now+300}
            return 200,{"descriptor":d,"signature":self.key.sign(b"MAXSAVE/telemetry-relay/v1\x00"+public_json(d)).hex()}
        if op=="challenge" and method=="POST" and not url.query:
            if len(raw)>2048 or not self.verify(json.loads(raw),now):return 400,{"error":"Invalid report"}
            return 200,self.challenge(raw,now//60)
        if op=="submit" and method=="POST" and not url.query:
            v=json.loads(raw)
            if not isinstance(v,dict) or set(v)!={"raw","challenge","nonce"} or not isinstance(v["raw"],str):return 400,{"error":"Invalid submission"}
            signed=v["raw"].encode("ascii");g=v["challenge"];n=v["nonce"]
            if len(signed)>2048 or not isinstance(g,dict) or set(g)!={"epoch","bits","tag"} or type(g["epoch"]) is not int or g["epoch"] not in (now//60,now//60-1) or type(n) is not int or not 0<=n<2**53:return 400,{"error":"Admission rejected"}
            expected=self.challenge(signed,g["epoch"])
            if type(g["bits"]) is not int or g["bits"]!=10 or not isinstance(g["tag"],str) or not TOKEN.fullmatch(g["tag"]) or not compare_digest(g["tag"],expected["tag"]) or int.from_bytes(hashlib.sha256(bytes.fromhex(expected["tag"])+n.to_bytes(8,"big")).digest(),"big")>=1<<246:return 400,{"error":"Admission rejected"}
            envelope=json.loads(signed)
            if not self.verify(envelope,now):return 400,{"error":"Invalid signature"}
            r=envelope["report"];identity=r["identity"];wallet=r.get("wallet","");stamp=r["timestamp"];rh=stamp//3600
            with self.lock:
                with self.connection() as db:
                    self.prune(db,hour)
                    old=db.execute("SELECT stamp,hour,wallet FROM latest WHERE identity=?",(identity,)).fetchone()
                    if old:
                        # Only a newer signed wallet report can move the active device.
                        if stamp<=old[0]:return 429,{"error":"Outdated report"}
                        prior=old
                        if wallet and wallet!=old[2]:
                            prior=db.execute("SELECT stamp,hour FROM samples WHERE identity=? AND wallet=? ORDER BY hour DESC LIMIT 1",(identity,wallet)).fetchone()
                            if rh==old[1] and db.execute("SELECT count(*) FROM samples WHERE identity=? AND hour=?",(identity,rh)).fetchone()[0]>=2:
                                return 429,{"error":"Wallet switch limit reached"}
                        if prior and (stamp-prior[0]<3300 or rh<=prior[1]):
                            return 429,{"error":"Report interval not reached"}
                    if not old and db.execute("SELECT COUNT(*) FROM latest").fetchone()[0]>=PUBLIC_CAPACITY:return 429,{"error":"Public telemetry capacity reached"}
                    row=(identity,wallet,rh,stamp,r["rate_milli_hs"],signed)
                    db.execute("INSERT INTO samples VALUES(?,?,?,?,?,?)",row)
                    db.execute("INSERT OR REPLACE INTO latest VALUES(?,?,?,?,?,?)",row)
                self.last_prune=hour
                # Update the hourly cache from the committed report, without a rescan.
                if self.snapshot is not None and self.snapshot[0]==hour:
                    _,_,rows=self.snapshot
                    lo,hi=0,len(rows)
                    while lo<hi:
                        mid=(lo+hi)//2
                        if rows[mid]["report"]["identity"]<identity:lo=mid+1
                        else:hi=mid
                    if lo<len(rows) and rows[lo]["report"]["identity"]==identity:
                        rows[lo]=envelope
                    else:
                        rows.insert(lo,envelope)
                    self.snapshot=(hour,now,rows)
            return 200,{"accepted":True}
        if method!="GET":return 405,{"error":"Method not allowed"}
        q=parse_qs(url.query,keep_blank_values=True,strict_parsing=True,max_num_fields=3)
        if any(len(v)!=1 for v in q.values()):return 400,{"error":"Invalid query"}
        if op in ("snapshot","reports"):
            if set(q)-{"wallet","after","limit"}:return 400,{"error":"Invalid query"}
            wallet=q.get("wallet",[None])[0];after=q.get("after",[""])[0];limit=q.get("limit",["100"])[0]
            if (wallet is not None and not TOKEN.fullmatch(wallet)) or (after and not TOKEN.fullmatch(after)) or not re.fullmatch("[1-9][0-9]{0,2}",limit) or int(limit)>100:return 400,{"error":"Invalid query"}
            limit=int(limit)
            with self.lock:
                if self.snapshot is None or self.snapshot[0]!=hour:
                    with self.connection() as db:
                        self.prune(db,hour)
                        rows=[json.loads(r[0]) for r in db.execute("SELECT envelope FROM latest WHERE hour BETWEEN ? AND ? ORDER BY identity",(hour-71,hour))]
                    self.last_prune=hour
                    self.snapshot=(hour,now,rows)
                _,observed,rows=self.snapshot
                selected=[e for e in rows if wallet is None or e["report"].get("wallet")==wallet]
                active=[e for e in selected if now-e["report"]["timestamp"]<=76*60]
                page=[e for e in selected if e["report"]["identity"]>after][:limit+1]
                value={"schema":1,"genesis":GENESIS,"source":"miner-reported","ledger_authority":False,"retention_seconds":PUBLIC_TTL,"observed_identities":len(selected),"active_identities":len(active),"rate_milli_hs":str(sum(e["report"]["rate_milli_hs"] for e in active)),"observed_at":observed,"reports":page[:limit],"next_cursor":page[limit-1]["report"]["identity"] if len(page)>limit else None}
                value["wallet_history"]=True
                if wallet is not None:value["wallet"]=wallet
                return 200,value
        if op=="history" and set(q) in ({"identity"},{"identity","wallet"}) and TOKEN.fullmatch(q["identity"][0]):
            identity=q["identity"][0]
            wallet=q.get("wallet",[None])[0]
            if wallet is not None and not TOKEN.fullmatch(wallet):return 400,{"error":"Invalid wallet"}
            with self.lock,self.connection() as db:
                clause,args=(" AND wallet=?",(wallet,)) if wallet else ("",())
                rows=db.execute("SELECT stamp,envelope FROM samples WHERE identity=?"+clause+" AND hour BETWEEN ? AND ? ORDER BY hour DESC,stamp DESC LIMIT 72",(identity,*args,hour-71,hour)).fetchall()
            return 200,{"schema":1,"genesis":GENESIS,"identity":identity,"retention_seconds":PUBLIC_TTL,"samples":[{"timestamp":s,"envelope":json.loads(e)} for s,e in reversed(rows)]}
        return 400,{"error":"Invalid query"}

class BridgeServer(ThreadingHTTPServer):
    def __init__(self, token, port=PORT, upstream_port=UPSTREAM_PORT, telemetry_tokens=None):
        if not TOKEN.fullmatch(token):
            raise ValueError("Token relay harus 64 karakter hex.")
        self.authorization = "Bearer " + token
        self.telemetry_tokens = telemetry_tokens or {}
        if self.telemetry_tokens and (set(self.telemetry_tokens) != {"GET", "POST"} or
                any(not TOKEN.fullmatch(v) for v in self.telemetry_tokens.values()) or
                len(set(self.telemetry_tokens.values()) | {token}) != 3):
            raise ValueError("Telemetry requires distinct read, write and relay tokens.")
        self.upstream_port = upstream_port
        self.slots = BoundedSemaphore(8)
        self.telemetry = {}
        self.telemetry_lock = Lock()
        self.public_lock = Lock()
        self.public_slots = BoundedSemaphore(2)
        self.public_telemetry = None
        self.public_secret = token
        super().__init__(("127.0.0.1", port), Handler)

    def process_request(self, request, client_address):
        if not self.slots.acquire(blocking=False):
            self.shutdown_request(request)
            return
        try:
            super().process_request(request, client_address)
        except BaseException:
            self.slots.release()
            raise

    def process_request_thread(self, request, client_address):
        try:
            request.settimeout(5)
            super().process_request_thread(request, client_address)
        finally:
            self.slots.release()


MONITOR_HTML = "<!doctype html><html lang=\"id\"><head><meta charset=\"utf-8\"><meta name=\"viewport\" content=\"width=device-width,initial-scale=1\"><meta name=\"theme-color\" content=\"#111b17\"><title>MAXSAVE · Monitor iMac</title><link rel=\"stylesheet\" href=\"/monitor/telemetry.css\"><script defer src=\"/monitor/telemetry.js\"></script></head><body><header>MAXSAVE <span>Independent relay</span></header><main><h1>Monitor mining</h1><p>Mode ringan · iMac · tanpa RandomX</p><section><h2>Worker privat</h2><label for=\"token\">Token READ iMac</label><div class=\"controls\"><input id=\"token\" type=\"password\" maxlength=\"64\" autocomplete=\"off\" spellcheck=\"false\"><button id=\"connect\">Hubungkan</button><button id=\"refresh\">Perbarui</button><button id=\"disconnect\">Putuskan</button></div><p id=\"status\" role=\"status\">Belum terhubung</p><div class=\"stats\"><div><span>Worker aktif (15 menit)</span><strong id=\"count\">—</strong></div><div><span>Gabungan hashrate 60 detik</span><strong id=\"rate\">—</strong></div></div><ul id=\"rows\"></ul><p>Data dilaporkan miner, bukan saldo atau bukti mining. Refresh otomatis 300 detik.</p></section></main></body></html>"
MONITOR_CSS = "*{box-sizing:border-box}body{margin:0;background:#101915;color:#e4eee8;font:16px system-ui,sans-serif}header{padding:18px 5%;border-bottom:1px solid #34483c;font-weight:700;letter-spacing:.08em}header span{font-size:12px;color:#a9beb0;letter-spacing:normal;margin-left:12px}main{max-width:900px;margin:auto;padding:24px 16px}h1{margin:0;font-size:30px}h2{font-size:20px}p,label,.stats span{color:#a9beb0;font-size:14px}section{background:#19261e;border:1px solid #34483c;border-radius:16px;padding:20px;margin-top:24px}.controls{display:flex;gap:8px;flex-wrap:wrap;margin:8px 0}input,button{font:inherit;color:inherit;background:#101915;border:1px solid #526b59;border-radius:8px;padding:10px;min-width:0}input{flex:1 1 180px}button{cursor:pointer}#connect{background:#286e49}.stats{display:grid;grid-template-columns:repeat(auto-fit,minmax(180px,1fr));gap:12px}.stats div,li{padding:16px;border:1px solid #34483c;border-radius:10px;background:#111b17}.stats strong{display:block;font-size:26px;margin-top:8px;color:#92e0b0}ul{list-style:none;padding:0;display:grid;gap:10px}li{white-space:pre-wrap;overflow-wrap:anywhere;font-size:14px;line-height:1.6}button:focus-visible,input:focus-visible{outline:2px solid #92e0b0}"
MONITOR_JS = "\"use strict\";\nconst el=id=>document.getElementById(id);\nlet token=\"\", pending=null;\nfunction clear(message){el(\"rows\").replaceChildren();el(\"count\").textContent=el(\"rate\").textContent=\"—\";el(\"status\").textContent=message;}\nasync function poll(){\n if(!token||pending||document.hidden)return;\n const c=new AbortController();pending=c;\n const timeout=setTimeout(()=>c.abort(),10000);\n try{\n const r=await fetch(\"/api/v2/monitor-telemetry\",{headers:{Authorization:\"Bearer \"+token},cache:\"no-store\",credentials:\"omit\",redirect:\"error\",signal:c.signal});\n if(!r.ok)throw Error(\"HTTP \"+r.status);\n const raw=await r.text();if(raw.length>32768)throw Error(\"Size\");\n const d=JSON.parse(raw);\n if(d.schema!==1||d.source!==\"miner-reported\"||d.ledger_authority!==false||d.ttl_seconds!==900||!Array.isArray(d.workers)||d.workers.length>32)throw Error(\"Schema\");\n const now=Math.floor(Date.now()/1000);\n const rows=d.workers.filter(w=>Number.isSafeInteger(w.received_at)&&w.received_at<=now+300&&now-w.received_at<900);\n if(pending!==c||c.signal.aborted)return;\n const rated=rows.filter(w=>typeof w.rate_60s===\"number\"&&Number.isFinite(w.rate_60s));\n el(\"status\").textContent=\"iMac online · \"+rows.length+\" worker · \"+new Date().toLocaleTimeString();\n el(\"count\").textContent=String(rows.length);\n el(\"rate\").textContent=rated.length?Math.round(rated.reduce((a,w)=>a+w.rate_60s,0))+\" H/s (\"+rated.length+\"/\"+rows.length+\")\":\"—\";\n el(\"rows\").replaceChildren();\n const fmt=v=>typeof v===\"number\"&&Number.isFinite(v)?v.toFixed(1)+\" H/s\":\"—\";\n for(const w of rows){const li=document.createElement(\"li\");li.textContent=w.worker+\" · \"+String(w.address).slice(0,8)+\"…\\n10s \"+fmt(w.rate_10s)+\" · 60s \"+fmt(w.rate_60s)+\" · 15m \"+fmt(w.rate_15m)+\"\\nPeak \"+fmt(w.peak_hs)+\" · \"+w.total_hashes+\" hashes · \"+new Date(w.received_at*1000).toLocaleTimeString();el(\"rows\").append(li);}\n }catch(e){if(pending===c)clear(\"Telemetry tidak tersedia\"+(/^HTTP [0-9]+$/.test(e.message)?\": \"+e.message:\"\"));}\n finally{clearTimeout(timeout);if(pending===c)pending=null;}\n}\nel(\"connect\").onclick=()=>{const v=el(\"token\").value.trim();el(\"token\").value=\"\";if(!/^[a-f0-9]{64}$/.test(v))return clear(\"Token tidak valid\");pending?.abort();pending=null;token=v;void poll();};\nel(\"refresh\").onclick=()=>void poll();\nel(\"disconnect\").onclick=()=>{token=\"\";pending?.abort();pending=null;clear(\"Terputus\");};\ndocument.addEventListener(\"visibilitychange\",()=>{if(document.hidden){pending?.abort();pending=null;clear(\"Tidak aktif\");}else void poll();});\nsetInterval(poll,300000);\n"


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def reply(self, status, body):
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Cache-Control", "no-store")
        if self.path == "/api/v2/monitor-telemetry" and self.headers.get("Origin") == "https://mobile.maxsave.workers.dev":
            self.send_header("Access-Control-Allow-Origin", "https://mobile.maxsave.workers.dev")
            self.send_header("Vary", "Origin")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_OPTIONS(self):
        if (self.path != "/api/v2/monitor-telemetry" or
                self.headers.get("Origin") != "https://mobile.maxsave.workers.dev" or
                self.headers.get("Access-Control-Request-Method") != "GET" or
                self.headers.get("Access-Control-Request-Headers", "").lower().strip() != "authorization"):
            return self.reply(403, b'{"error":"Forbidden"}')
        self.send_response(204)
        self.send_header("Access-Control-Allow-Origin", "https://mobile.maxsave.workers.dev")
        self.send_header("Access-Control-Allow-Methods", "GET")
        self.send_header("Access-Control-Allow-Headers", "Authorization")
        self.send_header("Vary", "Origin")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()

    def do_GET(self):
        url = urlsplit(self.path)
        if not (url.scheme or url.netloc or url.fragment) and url.path in ("/monitor/", "/monitor/telemetry.js", "/monitor/telemetry.css"):
            is_html = url.path == "/monitor/"
            is_css = url.path == "/monitor/telemetry.css"
            body = (MONITOR_HTML if is_html else MONITOR_CSS if is_css else MONITOR_JS).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8" if is_html else "text/css; charset=utf-8" if is_css else "text/javascript; charset=utf-8")
            self.send_header("Content-Security-Policy", "default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        self.forward()

    def do_POST(self):
        self.forward()

    def telemetry(self, url):
        def reply(status, value):
            self.reply(status, json.dumps(value, separators=(",", ":"), allow_nan=False).encode())
        if url.query or url.scheme or url.netloc or url.fragment:
            return reply(400, {"error": "Invalid route"})
        now = int(time.time())
        report = None
        if self.command == "POST":
            lengths = self.headers.get_all("Content-Length", [])
            if self.headers.get("Transfer-Encoding") is not None or len(lengths) != 1 or not re.fullmatch(r"[0-9]{1,4}", lengths[0]) or not 1 <= int(lengths[0]) <= 2048:
                return reply(400, {"error": "Invalid report"})
            try:
                raw = self.rfile.read(int(lengths[0]))
                if len(raw) != int(lengths[0]):
                    raise ValueError()
                report = json.loads(raw)
                if not isinstance(report, dict):
                    raise ValueError()
                def counter(v):
                    return type(v) is int and 0 <= v <= 2**53-1
                def rate(v):
                    return v is None or type(v) in (int, float) and 0 <= v <= 1e12 and math.isfinite(v)
                rates = ("rate_10s", "rate_60s", "rate_15m", "peak_hs")
                if (type(report.get("schema")) is not int or report["schema"] != 1 or
                    report.get("source") != "miner-reported" or report.get("ledger_authority") is not False or
                    not isinstance(report.get("worker"), str) or not re.fullmatch(r"[a-zA-Z0-9_-]{1,32}", report["worker"]) or
                    not isinstance(report.get("address"), str) or not TOKEN.fullmatch(report["address"]) or
                    not counter(report.get("timestamp")) or abs(report["timestamp"]-now)>300 or
                    not counter(report.get("total_hashes")) or not all(k in report and rate(report[k]) for k in rates)):
                    raise ValueError()
                report = {k:report[k] for k in ("worker","address","timestamp","total_hashes",*rates)}
                report["received_at"] = now
            except (ValueError, TypeError, OverflowError, RecursionError, OSError):
                return reply(400, {"error": "Invalid report"})
        with self.server.telemetry_lock:
            rows = self.server.telemetry
            for key in list(rows):
                if now-rows[key]["received_at"] >= 900:
                    del rows[key]
            if report is None:
                status, value = 200, {"schema":1,"source":"miner-reported","ledger_authority":False,
                                      "ttl_seconds":900,"workers":list(rows.values())}
            else:
                key = (report["worker"],report["address"])
                previous = rows.get(key)
                if previous and now-previous["received_at"]<60:
                    status, value = 429, {"error":"Rate limited"}
                elif previous and report["timestamp"]<=previous["timestamp"]:
                    status, value = 409, {"error":"Stale report"}
                elif previous is None and len(rows)>=32:
                    status, value = 429, {"error":"Worker capacity reached"}
                else:
                    rows[key]=report
                    status, value = 200, {"ok":True}
        return reply(status,value)

    def forward(self):
        url = urlsplit(self.path)
        headers = self.headers.get_all("Authorization", [])
        allowed = [self.server.authorization]
        if url.path == "/api/v2/monitor-telemetry" and self.command in self.server.telemetry_tokens:
            allowed.append("Bearer " + self.server.telemetry_tokens[self.command])
        if len(headers) != 1 or not any(compare_digest(headers[0].encode("latin-1"), value.encode("ascii")) for value in allowed):
            return self.reply(401, b'{"error":"Unauthorized"}')
        if url.path == "/api/v2/monitor-telemetry":
            return self.telemetry(url)
        if PUBLIC_PATH.fullmatch(url.path):
            if not self.server.public_slots.acquire(blocking=False):
                return self.reply(429,b'{"error":"Telemetry busy"}')
            try:
                raw=b""
                if self.command=="POST":
                    lengths=self.headers.get_all("Content-Length",[])
                    if self.headers.get("Transfer-Encoding") is not None or len(lengths)!=1 or not re.fullmatch(r"[0-9]{1,4}",lengths[0]) or not 1<=int(lengths[0])<=4096:
                        return self.reply(400,b'{"error":"Invalid body size"}')
                    raw=self.rfile.read(int(lengths[0]))
                    if len(raw)!=int(lengths[0]):return self.reply(400,b'{"error":"Incomplete body"}')
                with self.server.public_lock:
                    if self.server.public_telemetry is None:
                        self.server.public_telemetry=LocalPublicTelemetry(DATA,self.server.public_secret)
                status,value=self.server.public_telemetry.handle(self.command,url,raw,int(time.time()))
                return self.reply(status,public_json(value))
            except (ValueError,TypeError,KeyError,RecursionError):return self.reply(400,b'{"error":"Invalid telemetry request"}')
            except (OSError,sqlite3.Error,ImportError):return self.reply(503,b'{"error":"Local public telemetry unavailable"}')
            finally:self.server.public_slots.release()
        route = ROUTE.fullmatch(url.path)
        if not route or url.scheme or url.netloc or url.fragment:
            return self.reply(404, b'{"error":"Route unavailable"}')
        operation = route[1]
        if self.command == "POST" and operation not in ("blocks", "mempool", "peers"):
            return self.reply(405, b'{"error":"Method not allowed"}')
        if operation == "branch":
            valid_query = BRANCH_QUERY.fullmatch(url.query)
        elif operation == "blocks" and self.command == "GET":
            valid_query = not url.query or re.fullmatch(r"after=[0-9]{1,15}(&limit=60)?", url.query)
        elif operation == "block":
            valid_query = BLOCK_QUERY.fullmatch(url.query)
        elif operation == "monitor-history":
            valid_query = self.command == "GET" and re.fullmatch(r"period=(1h|3h|24h|7d|30d|all)(&wallet=[0-9a-f]{64})?", url.query)
        else:
            valid_query = not url.query or (self.command == "GET" and operation not in ("status", "monitor-stats", "peers")
                                            and CURSOR.fullmatch(url.query))
        if not valid_query:
            return self.reply(400, b'{"error":"Invalid cursor"}')
        body = None
        if self.command == "POST":
            lengths = self.headers.get_all("Content-Length", [])
            if self.headers.get("Transfer-Encoding") is not None or len(lengths) != 1 or not re.fullmatch(r"[0-9]{1,5}", lengths[0]):
                return self.reply(400, b'{"error":"Invalid body length"}')
            count = int(lengths[0])
            if not 1 <= count <= (1024 if operation == "peers" else MAX_BODY):
                return self.reply(413, b'{"error":"Invalid body size"}')
            body = self.rfile.read(count)
            if len(body) != count:
                return self.reply(400, b'{"error":"Incomplete body"}')
        try:
            status, raw = relay_request(self.command, self.path, body, self.server.upstream_port)
        except (OSError, HTTPException, ValueError):
            return self.reply(502, b'{"error":"Local relay unavailable"}')
        self.reply(status, raw)


def check_health(port, operation, token=None, *, timeout=8):
    path = "/api/v2/status" if operation == "status" else "/api/v2/branch?id=" + GENESIS
    stage = f"port {port} · {operation}"
    try:
        status, raw = relay_request("GET", path, None, port, token, timeout=timeout)
    except (OSError, HTTPException, ValueError) as error:
        raise RuntimeError(f"{stage} · {error}") from error
    if status != 200:
        raise RuntimeError(f"{stage} · HTTP {status}")
    try:
        value = json.loads(raw)
    except ValueError as error:
        raise RuntimeError(f"{stage} · respons JSON tidak valid") from error
    valid = isinstance(value, dict) and value.get("genesis") == GENESIS
    if operation == "status":
        valid = valid and value.get("database_ok") is True
    else:
        valid = valid and value.get("common") == GENESIS and isinstance(value.get("blocks"), list)
    if not valid:
        raise RuntimeError(f"{stage} · respons jaringan tidak cocok")
    return value


def check_bridge(token, *, require_branch=True):
    try:
        unauthorized, _ = relay_request("GET", "/api/v2/status", None, PORT, timeout=2)
    except (OSError, HTTPException, ValueError) as error:
        raise RuntimeError(f"port {PORT} · pemeriksaan akses · {error}") from error
    if unauthorized != 401:
        raise RuntimeError(f"port {PORT} · akses tanpa token mengembalikan HTTP {unauthorized} (harus 401)")
    value = check_health(PORT, "status", token, timeout=2)
    if require_branch:
        check_health(PORT, "branch", token, timeout=2)
    return value


def wait_for_bridge(token, *, require_branch=True):
    # LaunchAgent can wait for its 15-second throttle after a restart.
    deadline = time.monotonic() + 45
    while True:
        try:
            return check_bridge(token, require_branch=require_branch)
        except RuntimeError as error:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise RuntimeError(f"{error}. Log: {DATA / 'bridge-error.log'}") from error
            time.sleep(min(2, remaining))


def replace_script(script, content):
    temporary = None
    try:
        with NamedTemporaryFile(dir=script.parent, delete=False) as file:
            temporary = Path(file.name)
            file.write(content)
        os.replace(temporary, script)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def install():
    if sys.platform != "darwin":
        raise RuntimeError("Jalankan pemasangan di macOS.")
    upstream = check_health(UPSTREAM_PORT, "status")
    check_health(UPSTREAM_PORT, "branch")
    state = json.loads(subprocess.check_output([TAILSCALE, "status", "--json"], timeout=20))
    host = state.get("Self", {}).get("DNSName", "").rstrip(".")
    if state.get("BackendState") != "Running" or not host.endswith(".ts.net"):
        raise RuntimeError("Hubungkan Tailscale di iMac.")
    raw = subprocess.check_output([TAILSCALE, "serve", "status", "--json"], timeout=20)
    config = (json.loads(raw) or {}) if raw.strip() else {}
    address = f"{host}:{TLS_PORT}"
    web = config.get("Web", {}).get(address)
    existing = config.get("TCP", {}).get(str(TLS_PORT))
    if (existing or web) and (
        web != {"Handlers": {"/": {"Proxy": f"http://127.0.0.1:{PORT}"}}}
        or not (existing or {}).get("HTTPS")
        or not config.get("AllowFunnel", {}).get(address)
    ):
        raise RuntimeError(f"Port HTTPS {TLS_PORT} Tailscale sudah dipakai layanan lain.")

    DATA.mkdir(mode=0o700, exist_ok=True)
    token_file = DATA / "relay-token"
    try:
        descriptor = os.open(token_file, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        if not TOKEN.fullmatch(token_file.read_text().strip()):
            raise RuntimeError(f"Format token relay rusak di {token_file}.")
    else:
        with os.fdopen(descriptor, "w") as file:
            file.write(secrets.token_hex(32) + "\n")
    token = token_file.read_text().strip()

    script = DATA / "imac-relay-bridge.py"
    src = Path(__file__).resolve()
    plist = Path.home() / "Library/LaunchAgents" / (LABEL + ".plist")
    settings = {
        "Label": LABEL, "ProgramArguments": [sys.executable, "-B", str(script), "serve"],
        "RunAtLoad": True, "KeepAlive": True, "ThrottleInterval": 15,
        "StandardOutPath": str(DATA / "bridge.log"),
        "StandardErrorPath": str(DATA / "bridge-error.log"),
    }
    domain = f"gui/{os.getuid()}"
    job = f"{domain}/{LABEL}"
    if plist.is_file() and plistlib.loads(plist.read_bytes()) != settings:
        raise RuntimeError(f"LaunchAgent {plist} sudah memakai konfigurasi lain.")
    if not plist.exists():
        plist.parent.mkdir(parents=True, exist_ok=True)
        with plist.open("xb") as file:
            plistlib.dump(settings, file)
    loaded = subprocess.run(["/bin/launchctl", "print", job],
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=20)
    previous = script.read_bytes() if script.exists() else None
    content = src.read_bytes()
    changed = previous != content
    if loaded.returncode != 0:
        with socket.socket() as listener:
            listener.bind(("127.0.0.1", PORT))
    elif previous is None:
        raise RuntimeError(f"Script LaunchAgent tidak ditemukan di {script}.")
    if changed:
        replace_script(script, content)
    try:
        if loaded.returncode != 0:
            subprocess.run(["/bin/launchctl", "bootstrap", domain, str(plist)], timeout=20, check=True)
        elif changed:
            subprocess.run(["/bin/launchctl", "kickstart", "-k", job], timeout=20, check=True)
        wait_for_bridge(token)
    except (OSError, RuntimeError, subprocess.SubprocessError) as error:
        if changed and loaded.returncode == 0:
            replace_script(script, previous)
            subprocess.run(["/bin/launchctl", "kickstart", "-k", job], timeout=20, check=True)
            try:
                wait_for_bridge(token, require_branch=False)
            except RuntimeError as rollback_error:
                raise RuntimeError(f"Pembaruan gagal ({error}). Pemeriksaan rollback gagal ({rollback_error}).") from error
            raise RuntimeError(f"Pembaruan gagal ({error}). Bridge sebelumnya sudah aktif kembali.") from error
        raise
    if not existing:
        subprocess.run([TAILSCALE, "funnel", "--bg", f"--https={TLS_PORT}",
                        f"http://127.0.0.1:{PORT}"], timeout=60, check=True)
    print(f"Gateway Mobile: https://{address}")
    print(f"Arsip lokal: blok {upstream.get('local_height')} · frame {upstream.get('journal_sequence')}")
    print(f"Token Worker tersimpan di {token_file}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("install", "serve", "diagnose"))
    args = parser.parse_args()
    try:
        if args.command == "install":
            install()
        elif args.command == "serve":
            token = (DATA / "relay-token").read_text().strip()
            check_health(UPSTREAM_PORT, "status")
            telemetry_tokens = {}
            paths = {method: DATA / name for method, name in (("GET", "telemetry-read-token"), ("POST", "telemetry-write-token"))}
            if any(p.exists() for p in paths.values()):
                telemetry_tokens = {method: p.read_text().strip() for method, p in paths.items()}
            with BridgeServer(token, telemetry_tokens=telemetry_tokens) as server:
                server.serve_forever()
        else:
            upstream = check_health(UPSTREAM_PORT, "status")
            print(f"Relay lokal {UPSTREAM_PORT} · blok {upstream.get('local_height')}", flush=True)
            check_health(UPSTREAM_PORT, "branch")
            print(f"Relay lokal {UPSTREAM_PORT} · branch OK", flush=True)
            token = (DATA / "relay-token").read_text().strip()
            check_bridge(token)
            print(f"Bridge {PORT} · autentikasi, status dan branch OK")
    except (OSError, RuntimeError, ValueError, HTTPException, subprocess.SubprocessError) as error:
        parser.exit(1, f"Gateway Mobile iMac: {error}\n")


if __name__ == "__main__":
    main()

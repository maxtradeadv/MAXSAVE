"""Isolated, loopback-only trial using a read-only journal and signed claim export.
Requires the previously CI-tested mobile build, not a production deployment.
The existing browser proof verifier remains responsible for validating the archive.
"""
import argparse
import base64
import hashlib
import json
import mimetypes
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import zipfile
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path, PurePosixPath
from urllib.parse import urlsplit

GENESIS="c481fc8b33c7afc45acb8c5d740a81789a69b7895309283aa5145328eef5d389"
ARTIFACT_SHA="076047a0b4fdd027aa914ff801addd739b872c53815b10e0a92686caa31a96e5"
SOURCE=Path(__file__).resolve().parent
CSP="default-src 'self'; script-src 'self' 'wasm-unsafe-eval'; connect-src 'self'; worker-src 'self' blob:; object-src 'none'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'"

def prepare(artifact,directory):
    if artifact.stat().st_size>16*1024*1024 or hashlib.sha256(artifact.read_bytes()).hexdigest()!=ARTIFACT_SHA:
        raise ValueError("Wrong CI artifact or archive digest")
    with zipfile.ZipFile(artifact) as archive:
        entries=archive.infolist()
        if len(entries)>512 or sum(item.file_size for item in entries)>64*1024*1024:
            raise ValueError("Archive exceeds trial bounds")
        for item in entries:
            name=PurePosixPath(item.filename)
            if name.is_absolute() or ".." in name.parts or "\\" in item.filename or (item.external_attr>>16)&0o170000==0o120000:
                raise ValueError("Unsafe archive entry")
            if item.is_dir():
                continue
            dest=directory.joinpath(*name.parts)
            dest.parent.mkdir(parents=True,exist_ok=True)
            with archive.open(item) as source,dest.open("xb") as output:
                shutil.copyfileobj(source,output)
    # Only overlay monitor and telemetry code; never substitute proof workers,
    # native mining binaries, header or ledger code.
    for name in ("monitor/monitor.mjs","monitor/index.html","monitor/monitor.css","public-monitor-model.mjs","public-device-local.mjs","public-telemetry-mobile.mjs"):
        shutil.copyfile(SOURCE/name,directory/name)
    subprocess.run([sys.executable,str(SOURCE/"package-offline.py"),str(directory)],check=True)

def read_only(path):
    return sqlite3.connect(path.resolve().as_uri()+"?mode=ro",uri=True,timeout=2)

def archive_status(db):
    row=db.execute("SELECT config FROM lab_identity WHERE id=1").fetchone()
    if not row or not isinstance(row[0],str) or not row[0].startswith("maxsave-v2:"+GENESIS+":"):
        raise ValueError("Wrong journal network")
    size=db.execute("SELECT COALESCE(MAX(seq),0) FROM lab_blocks").fetchone()[0]
    if type(size) is not int or not 0<=size<=10000:
        raise ValueError("Journal outside current monitor trial bounds")
    return {"genesis":GENESIS,"database_ok":True,"emission_version":4,"cached_blocks":size,"ledger_authority":False}

def archive_page(db,after):
    rows=[]
    for seq,ident,raw,payload in db.execute("SELECT seq,block_id,raw,payload FROM lab_blocks WHERE seq>? ORDER BY seq LIMIT 8",(after,)):
        if len(raw)!=120 or len(payload)>65536 or hashlib.sha256(hashlib.sha256(raw).digest()).digest()!=ident or hashlib.sha256(payload).digest()!=raw[40:72]:
            raise ValueError("Corrupt archive row")
        rows.append(dict(seq=seq,id=ident.hex(),parent=raw[8:40].hex(),data=base64.b64encode(raw+payload).decode("ascii")))
    return {"blocks":rows}

class Handler(BaseHTTPRequestHandler):
    def log_message(self,*args):
        pass
    def send(self,status,raw,kind="application/json"):
        self.send_response(status)
        self.send_header("Content-Type",kind)
        self.send_header("Content-Length",str(len(raw)))
        self.send_header("Cache-Control","no-store")
        self.send_header("Content-Security-Policy",CSP)
        self.send_header("Referrer-Policy","no-referrer")
        self.send_header("X-Content-Type-Options","nosniff")
        self.end_headers()
        self.wfile.write(raw)
    def json(self,status,value):
        self.send(status,json.dumps(value,separators=(",",":")).encode())
    def do_GET(self):
        if self.headers.get_all("Host")!=["127.0.0.1:"+str(self.server.server_port)]:
            return self.json(403,{"error":"Loopback trial only"})
        try:
            u=urlsplit(self.path)
            if u.scheme or u.netloc or u.fragment:
                raise ValueError("Invalid route")
            if u.path=="/api/v2/status" and not u.query:
                return self.json(200,archive_status(self.server.journal))
            if u.path=="/api/v2/blocks" and re.fullmatch(r"after=[0-9]{1,5}",u.query):
                return self.json(200,archive_page(self.server.journal,int(u.query[6:])))
            if u.path=="/trial-device-claims.json" and not u.query:
                return self.send(200,self.server.claims)
            if u.path.startswith(("/api/","/backup/")):
                return self.json(404,{"error":"Read-only trial"})
            route={"/":"index.html","/monitor/":"monitor/index.html"}.get(u.path,u.path.lstrip("/"))
            if not re.fullmatch(r"(?:monitor/)?[a-zA-Z0-9_.-]+",route) or route in (".",".."):
                return self.json(404,{"error":"Not found"})
            asset=self.server.root/route
            if not asset.is_file():
                return self.json(404,{"error":"Not found"})
            kind={".mjs":"text/javascript",".js":"text/javascript",".wasm":"application/wasm",".webmanifest":"application/manifest+json"}.get(asset.suffix,mimetypes.guess_type(str(asset))[0] or "application/octet-stream")
            return self.send(200,asset.read_bytes(),kind)
        except (ValueError,sqlite3.Error,OSError,TypeError):
            return self.json(400,{"error":"Trial data unavailable"})
    def do_POST(self):
        self.json(405,{"error":"Read-only trial"})

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--artifact",type=Path,required=True)
    parser.add_argument("--journal",type=Path,required=True)
    parser.add_argument("--claims",type=Path,required=True)
    parser.add_argument("--port",type=int,default=18765)
    args=parser.parse_args()
    if not 1024<=args.port<=65535 or args.claims.stat().st_size>2000000:
        parser.error("Invalid trial port or bundle size")
    claims=args.claims.read_bytes()
    with tempfile.TemporaryDirectory(prefix="maxsave-monitor-trial-") as temp:
        root=Path(temp)
        prepare(args.artifact,root)
        journal=read_only(args.journal)
        try:
            status=archive_status(journal)
            with HTTPServer(("127.0.0.1",args.port),Handler) as server:
                server.root,server.journal,server.claims=root,journal,claims
                print("Archive frames:",status["cached_blocks"],flush=True)
                print("Trial: http://127.0.0.1:"+str(args.port)+"/monitor/?trial=local",flush=True)
                print("Read-only; no public listener or mining writes.",flush=True)
                try:server.serve_forever()
                except KeyboardInterrupt:pass
        finally:journal.close()

if __name__=="__main__":
    main()

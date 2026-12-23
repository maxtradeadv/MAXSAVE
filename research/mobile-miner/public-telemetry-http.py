"""Loopback-only research HTTP adapter for permissionless telemetry.
Never expose this test service through a tunnel or reverse proxy.
"""
import importlib.util
import json
import threading
import time
from http.server import HTTPServer, BaseHTTPRequestHandler
from pathlib import Path
from urllib.parse import urlsplit, parse_qs
from urllib.request import Request, build_opener, ProxyHandler, HTTPRedirectHandler
from urllib.error import HTTPError

spec=importlib.util.spec_from_file_location("public_telemetry",Path(__file__).with_name("public-telemetry.py"))
protocol=importlib.util.module_from_spec(spec)
spec.loader.exec_module(protocol)

class ResearchServer(HTTPServer):
    def __init__(self, origin, path, key, gate, port=0, clock=time.time):
        self.origin=protocol.relay_seeds([origin])[0]
        self.key,self.gate,self.clock=key,gate,clock
        self.store=protocol.DiskRelayStore(path,gate)
        # SQLite connection stays in the thread that serves requests.
        self.store.close()
        self.path=path
        super().__init__(("127.0.0.1",port), Handler)
    def serve_forever(self,poll_interval=0.1):
        self.store=protocol.DiskRelayStore(self.path,self.gate)
        try:
            super().serve_forever(poll_interval)
        finally:
            self.store.close()
    def get_request(self):
        sock,addr=super().get_request()
        sock.settimeout(2)
        return sock,addr

class Handler(BaseHTTPRequestHandler):
    def log_message(self,*args):
        pass
    def reply(self,status,data):
        raw=json.dumps(data,separators=(",",":")).encode("ascii")
        self.send_response(status)
        self.send_header("Content-Type","application/json")
        self.send_header("Cache-Control","no-store")
        self.send_header("X-Content-Type-Options","nosniff")
        self.send_header("Content-Length",str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)
    def body(self):
        lengths=self.headers.get_all("Content-Length",[])
        if self.headers.get("Transfer-Encoding") is not None or len(lengths)!=1 or not lengths[0].isascii() or not lengths[0].isdigit() or len(lengths[0])>4:
            raise ValueError("invalid body")
        size=int(lengths[0])
        if not 1<=size<=4096:
            raise ValueError("invalid size")
        raw=self.rfile.read(size)
        if len(raw)!=size:
            raise ValueError("truncated")
        return raw
    def do_GET(self):
        now=int(self.server.clock())
        try:
            url=urlsplit(self.path)
            if url.scheme or url.netloc or url.fragment:
                raise ValueError("invalid route")
            if url.path=="/telemetry/v1/descriptor" and not url.query:
                return self.reply(200,protocol.relay_descriptor(self.server.key,self.server.origin,0,1,now))
            if url.path=="/telemetry/v1/snapshot" and url.query=="limit=20":
                page=self.server.store.page(now,limit=20)
                return self.reply(200,dict(page,schema=1,genesis=protocol.GENESIS,
                    source="miner-reported",ledger_authority=False,observed_at=now,
                    retention_seconds=protocol.RETENTION_SECONDS))
            if url.path=="/telemetry/v1/reports":
                q=parse_qs(url.query,keep_blank_values=True,strict_parsing=True,max_num_fields=2)
                if set(q)-{"after","limit"} or any(len(v)!=1 for v in q.values()):
                    raise ValueError("invalid query")
                return self.reply(200,self.server.store.page(now,q.get("after",[""])[0],int(q.get("limit",["128"])[0])))
            return self.reply(404,{"error":"Not found"})
        except (ValueError,RecursionError):
            return self.reply(400,{"error":"Invalid request"})
    def do_POST(self):
        now=int(self.server.clock())
        try:
            if self.path=="/telemetry/v1/challenge":
                raw=self.body()
                if len(raw)>2048:
                    raise ValueError("invalid envelope")
                return self.reply(200,self.server.gate.challenge(raw,now))
            if self.path=="/telemetry/v1/submit":
                data=json.loads(self.body())
                if not isinstance(data,dict) or set(data)!={"raw","challenge","nonce"} or not isinstance(data["raw"],str):
                    raise ValueError("invalid submission")
                raw=data["raw"].encode("ascii")
                ok=self.server.store.ingest(raw,data["challenge"],data["nonce"],now)
                return self.reply(200 if ok else 400,{"accepted":ok})
            return self.reply(404,{"error":"Not found"})
        except (ValueError,RecursionError):
            return self.reply(400,{"error":"Invalid request"})

class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):
        return None

class LoopbackTransport:
    """Explicit test origin-to-port mapping. No DNS, proxy or public egress."""
    def __init__(self,ports):
        if not isinstance(ports,dict) or not 1<=len(ports)<=8 or any(type(p) is not int or not 1<=p<=65535 for p in ports.values()):
            raise ValueError("invalid local mapping")
        self.ports=dict(ports)
        self.opener=build_opener(ProxyHandler({}),NoRedirect())
    def request(self,origin,path,data=None,limit=2048):
        if origin not in self.ports:
            raise ValueError("unknown origin")
        req=Request("http://127.0.0.1:"+str(self.ports[origin])+path,data=data,headers={"Content-Type":"application/json"})
        with self.opener.open(req,timeout=3) as response:
            raw=response.read(limit+1)
        if len(raw)>limit:
            raise ValueError("oversized response")
        return raw
    def descriptor(self,origin):
        return self.request(origin,"/telemetry/v1/descriptor")
    def challenge(self,origin,raw):
        return json.loads(self.request(origin,"/telemetry/v1/challenge",raw))
    def submit(self,origin,raw,challenge,nonce):
        data=json.dumps(dict(raw=raw.decode("ascii"),challenge=challenge,nonce=nonce),separators=(",",":")).encode("ascii")
        return json.loads(self.request(origin,"/telemetry/v1/submit",data))=={"accepted":True}
    def page(self,origin):
        return json.loads(self.request(origin,"/telemetry/v1/reports?limit=128",limit=262144))

"""Loopback-only experimental peer service. No wallet endpoints or private keys.

Use an independently administered HTTPS reverse proxy for remote experiments.
Single request worker serializes journal access; not public Internet hardened.
"""
import base64
import json
import time
import io
from http.server import HTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlsplit,parse_qs
from pow_header_candidate import ResearchHeader
from peer_v2 import branch_checkpoint, CATCHUP_PAGE, MAX_PAGE
from maxsave.public_mempool import package_bytes,package_id,validated_packages

# (listener-wide limit, per socket-source limit) in a 60-second window.
READ_ADMISSION_LIMITS = (512, 192)
WRITE_ADMISSION_LIMITS = (32, 24)
PEER_ADMISSION_LIMITS = (24, 8)
MONITOR_ADMISSION_LIMITS = (64, 48)
MONITOR_ROUTES = ("/api/v2/monitor-stats", "/api/v2/monitor-history")

class PeerService(HTTPServer):
    def __init__(self,address,journal,genesis,*,lan_client=None,handler_class=None,discovery=None):
        from peer_v2 import lan_address
        if address[0]!="127.0.0.1" and not (lan_address(address[0]) and lan_address(lan_client)):
            raise ValueError("research service requires loopback or explicit private LAN bind and client")
        self.lan_client=lan_client
        self.journal=journal
        self.genesis=genesis
        self.discovery=discovery
        self.packages={}
        self.sequence=0
        self.window=0
        self.admissions = {"read": {}, "write": {}, "peers": {}, "monitor": {}}
        self.admission_totals = dict.fromkeys(self.admissions, 0)
        super().__init__(address,handler_class or Handler)

    def verify_request(self,request,client_address):
        return self.lan_client is None or client_address[0]==self.lan_client

    def validate_package(self, parent, package):
        return validated_packages(
            parent, [package], self.genesis, "0" * 64,
            apply_transaction=self.journal.chain.validate_mempool_transaction,
        ) == package

    def prune_packages(self):
        now=time.monotonic()
        parent=self.journal.chain.entries[self.journal.chain.tip]
        retained={}
        for ident,(seq,data,expiry) in self.packages.items():
            if expiry<=now:continue
            package=json.loads(base64.b64decode(data,validate=True))
            if self.validate_package(parent, package):
                retained[ident]=(seq,data,expiry)
        self.packages=retained

    def pending_packages(self):
        self.prune_packages()
        return [json.loads(base64.b64decode(data,validate=True)) for _,data,_ in self.packages.values()]

    def accept_package(self,package):
        raw=package_bytes(package)
        ident=package_id(package)
        parent=self.journal.chain.entries[self.journal.chain.tip]
        if not self.validate_package(parent, package):
            raise ValueError("invalid package")
        self.prune_packages()
        if ident not in self.packages:
            if len(self.packages)>=64:raise OverflowError("capacity")
            self.sequence+=1
            self.packages[ident]=(self.sequence,base64.b64encode(raw).decode("ascii"),time.monotonic()+3600)
        return ident

    def import_packages(self,candidates):
        # Pull gossip: same validation as direct POST, no signing or ledger authority.
        for index,package in enumerate(candidates):
            if index>=64:break
            try:self.accept_package(package)
            except (ValueError,TypeError,IndexError,OverflowError,RecursionError):continue


    def admit(self, source, *, write, discovery=False, monitor=False):
        window = int(time.monotonic() // 60)
        if window != self.window:
            self.window = window
            for sources in self.admissions.values():
                sources.clear()
            self.admission_totals = dict.fromkeys(self.admissions, 0)
        if discovery:
            bucket, limits = "peers", PEER_ADMISSION_LIMITS
        elif monitor:
            bucket, limits = "monitor", MONITOR_ADMISSION_LIMITS
        elif write:
            bucket, limits = "write", WRITE_ADMISSION_LIMITS
        else:
            bucket, limits = "read", READ_ADMISSION_LIMITS
        sources = self.admissions[bucket]
        source_count = sources.get(source, 0)
        global_limit, source_limit = limits
        if self.admission_totals[bucket] >= global_limit or source_count >= source_limit:
            return False
        sources[source] = source_count + 1
        self.admission_totals[bucket] += 1
        return True

FRAME_TIMEOUT=5.0
MAX_HEADER_BYTES=16384

class DeadlineReader(io.RawIOBase):
    """One monotonic receive deadline across every buffered socket read."""
    def __init__(self,sock,deadline):
        super().__init__()
        self.sock=sock
        self.deadline=deadline
        self.remaining_bytes=MAX_HEADER_BYTES+90000

    def readable(self):return True

    def readinto(self,buffer):
        remaining=self.deadline-time.monotonic()
        if remaining<=0:raise TimeoutError("peer request deadline exceeded")
        if self.remaining_bytes<=0:raise ValueError("peer request byte budget")
        self.sock.settimeout(remaining)
        size=self.sock.recv_into(memoryview(buffer)[:self.remaining_bytes])
        self.remaining_bytes-=size
        return size

class Handler(BaseHTTPRequestHandler):
    def setup(self):
        super().setup()
        self.rfile.close()
        self.deadline=time.monotonic()+FRAME_TIMEOUT
        self.rfile=io.BufferedReader(DeadlineReader(self.connection,self.deadline))
        self.connection.settimeout(FRAME_TIMEOUT)

    def handle(self):
        # HTTP/1.0 response closes after one request; no deadline renewal.
        try:super().handle()
        except (OSError,ValueError):self.close_connection=True

    def reception_complete(self):
        if time.monotonic()>self.deadline:raise TimeoutError("peer request deadline exceeded")
        # Native validation and durable storage are outside the receive budget.
        self.connection.settimeout(FRAME_TIMEOUT)

    def log_message(self,*args):pass
    def reply(self,obj,status=200):
        raw=json.dumps(obj,separators=(",",":")).encode("ascii")
        self.send_response(status)
        self.send_header("Content-Type","application/json")
        self.send_header("Content-Length",str(len(raw)))
        self.send_header("Cache-Control","no-store")
        self.end_headers()
        self.wfile.write(raw)
    def do_GET(self):
        try:
            self.reception_complete()
            u=urlsplit(self.path)
            if len(self.path)>1024:raise ValueError("path")
            s=self.server
            if not s.admit(self.client_address[0], write=False, discovery=u.path=="/api/v2/peers",
                           monitor=u.path in MONITOR_ROUTES):
                return self.reply({"error":"rate limit"},429)
            if u.path in ("/api/v2/archive","/api/v2/ledger-snapshot"):
                root = getattr(s, "rolling_dir", None)
                if root is None:
                    return self.reply({"error":"not found"},404)
                from archive_io import serve
                try:
                    result = serve(root, u.path.rsplit("/",1)[1], u.query)
                except (OSError, ValueError, KeyError, TypeError):
                    return self.reply({"error":"unavailable"},404)
                return self.reply(result)
            if u.path=="/api/v2/status":
                tip=s.journal.chain.entries[s.journal.chain.tip]
                return self.reply({**branch_checkpoint(s.journal.chain,tip),"genesis":s.genesis.hex(),"emission_version":4,"database_ok":True,"ledger_authority":False,"archive_complete":False,"branch_locator":True,"block_page_limit":CATCHUP_PAGE,"local_tip":tip.block_id.hex(),"local_height":tip.height,"journal_sequence":s.journal.db.execute("SELECT COALESCE(MAX(seq),0) FROM lab_blocks").fetchone()[0],"local_issued_atoms":str(tip.state.issued if tip.state else 0)})
            if u.path=="/api/v2/peers":
                if u.query or s.discovery is None:return self.reply({"error":"not found"},404)
                return self.reply(s.discovery.advertise())
            if u.path=="/api/v2/monitor-history":
                from monitor_index import MonitorIndex,PERIODS
                import re
                q=parse_qs(u.query,keep_blank_values=True,strict_parsing=True)
                if set(q)-{"wallet","period"} or any(len(v)!=1 for v in q.values()):
                    raise ValueError("monitor query")
                wallet=q.get("wallet",[None])[0]
                period=q.get("period",["all"])[0]
                if (wallet is not None and not re.fullmatch("[0-9a-f]{64}",wallet)) or period not in PERIODS:
                    raise ValueError("monitor query")
                index=getattr(s,"monitor_index",None)
                if index is None:
                    index=s.monitor_index=MonitorIndex(s.journal)
                return self.reply(index.snapshot(wallet,period))
            if u.path=="/api/v2/monitor-stats":
                if u.query:raise ValueError("unexpected query")
                chain=s.journal.chain
                tip_id=chain.tip
                # Header metadata only, with a bounded sample; no proof replay.
                tip=chain._header_entry(tip_id)
                cached=getattr(s,"monitor_stats",None)
                if cached is None or cached["tip"]!=tip_id.hex():
                    start=tip
                    while start.height and tip.height-start.height<256 and tip.timestamp-start.timestamp<86400:
                        start=chain._header_entry(start.parent)
                    blocks=tip.height-start.height
                    seconds=tip.timestamp-start.timestamp
                    work=tip.cumulative_work-start.cumulative_work
                    # Fetch full ledger only once per distinct tip.
                    state=chain.entries[tip_id].state
                    cached={"schema":1,"genesis":s.genesis.hex(),"tip":tip_id.hex(),
                            "height":tip.height,"timestamp":tip.timestamp,
                            "issued_atoms":str(state.issued if state else 0),
                            "cumulative_work":str(tip.cumulative_work),
                            "sample_blocks":blocks,"sample_seconds":seconds,
                            "sample_work":str(work),
                            "hashrate_hs":work/seconds if blocks>=2 and seconds>0 else None,
                            "source":"node-reported","ledger_authority":False}
                    s.monitor_stats=cached
                # Refresh rolling windows only on a stats request, at most once
                # per minute for an unchanged tip. No timer or block listener.
                minute=int(time.time())//60
                if "pow_samples" not in cached or getattr(s,"pow_minute",None)!=minute:
                    from monitor_index import MonitorIndex
                    index=getattr(s,"monitor_index",None)
                    if index is None:
                        index=s.monitor_index=MonitorIndex(s.journal)
                    cached["pow_samples"]=index.pow_samples()
                    s.pow_minute=minute
                return self.reply(cached)
            if u.path=="/api/v2/branch":
                # Hash-addressed active suffix; independent of journal sequence.
                # A matching locator is only a transport hint.
                locators=parse_qs(u.query).get("id",[])
                if not 1<=len(locators)<=12:raise ValueError("locator count")
                ids=[]
                for ident in locators:
                    if len(ident)!=64:raise ValueError("locator identity")
                    ids.append(bytes.fromhex(ident))
                chain=s.journal.chain
                tip=chain._header_entry(chain.tip)
                common=None
                for ident in ids:
                    if ident not in chain.entries:continue
                    entry=chain._header_entry(ident)
                    if entry.height<=tip.height and chain.ancestor_header(tip.block_id,entry.height).block_id==ident:
                        common=entry
                        break
                if common is None:return self.reply({"error":"no common ancestor"},404)
                rows=[]
                for height in range(common.height+1,min(common.height+8,tip.height)+1):
                    ident=chain.ancestor_header(tip.block_id,height).block_id
                    raw,payload=s.journal.db.execute("SELECT raw,payload FROM lab_blocks WHERE block_id=?",(ident,)).fetchone()
                    rows.append({"id":ident.hex(),"data":base64.b64encode(raw+payload).decode("ascii")})
                return self.reply({**branch_checkpoint(chain,tip),"genesis":s.genesis.hex(),"common":common.block_id.hex(),"tip":tip.block_id.hex(),"blocks":rows})
            if u.path=="/api/v2/block":
                ident=parse_qs(u.query).get("id",[""])[0]
                if len(ident)!=64:raise ValueError("block identity")
                raw_id=bytes.fromhex(ident)
                row=s.journal.db.execute("SELECT raw,payload FROM lab_blocks WHERE block_id=?",(raw_id,)).fetchone()
                if row is None:return self.reply({"error":"not found"},404)
                raw,payload=row
                if ResearchHeader.decode(raw).block_id!=raw_id:raise ValueError("journal identity")
                return self.reply({"genesis":s.genesis.hex(),"id":ident,"data":base64.b64encode(raw+payload).decode("ascii"),"validated_ledger":False})
            if u.path not in ("/api/v2/blocks","/api/v2/mempool"):return self.reply({"error":"not found"},404)
            q=parse_qs(u.query)
            after=q.get("after",["0"])[0]
            if not after.isascii() or not after.isdecimal() or len(after)>15:raise ValueError("cursor")
            n=int(after)
            if u.path.endswith("/blocks"):
                rows=[]
                limit=CATCHUP_PAGE if q.get("limit")==[str(CATCHUP_PAGE)] else MAX_PAGE
                size=0
                for seq,ident,raw,payload in s.journal.db.execute("SELECT seq,block_id,raw,payload FROM lab_blocks WHERE seq>? ORDER BY seq LIMIT ?",(n,limit)):
                    # Base64 plus conservative envelope, IDs and sequence overhead.
                    size+=4*((len(raw)+len(payload)+2)//3)+256
                    if size>790000:break
                    h=ResearchHeader.decode(raw)
                    if h.block_id!=ident:raise ValueError("journal identity")
                    rows.append({"seq":seq,"id":ident.hex(),"parent":h.parent.hex(),"data":base64.b64encode(raw+payload).decode("ascii")})
                return self.reply({"genesis":s.genesis.hex(),"validated_ledger":False,"blocks":rows})
            s.prune_packages()
            rows=[{"seq":seq,"id":k,"data":data} for k,(seq,data,expiry) in s.packages.items() if seq>n][:8]
            return self.reply({"genesis":s.genesis.hex(),"validated_ledger":False,"packages":rows})
        except (ValueError,TypeError,KeyError,OverflowError):self.reply({"error":"invalid request"},400)
    def do_POST(self):
        try:
            s=self.server
            offering = self.path == "/api/v2/peers" and s.discovery is not None
            if self.path not in ("/api/v2/blocks","/api/v2/mempool") and not offering:
                return self.reply({"error":"not found"},404)
            if self.headers.get("Transfer-Encoding") or len(self.headers.get_all("Content-Length",[]))!=1:raise ValueError("length")
            n=int(self.headers["Content-Length"])
            if not 1<=n<=(1024 if offering else 90000):raise ValueError("length")
            if not s.admit(self.client_address[0], write=True, discovery=offering):
                return self.reply({"error":"rate limit"},429)
            encoded=self.rfile.read(n)
            if len(encoded)!=n:raise ValueError("truncated peer body")
            self.reception_complete()
            body=json.loads(encoded)
            if offering:
                if body.get("genesis") != s.genesis.hex():raise ValueError("network")
                if not s.discovery.accept_offer(body["url"]):return self.reply({"error":"peer inbox full"},429)
                return self.reply({"genesis": s.genesis.hex(), "received": True},202)
            if body.get("genesis")!=s.genesis.hex() or body.get("emission_version")!=4:raise ValueError("network")
            data=body["data"]
            if not isinstance(data,str) or len(data)>87600:raise ValueError("frame")
            raw=base64.b64decode(data,validate=True)
            if self.path.endswith("/blocks"):
                if not 120<=len(raw)<=65656:raise ValueError("frame")
                e=s.journal.accept(raw[:120],raw[120:],local_time=int(time.time()))
                print("Peer block accepted · height %d · %s"%(e.height,e.block_id.hex()),flush=True)
                return self.reply({"id":e.block_id.hex(),"cached":True,"validated_ledger":False})
            package=json.loads(raw)
            if package_bytes(package)!=raw:raise ValueError("canonical package")
            try:ident=s.accept_package(package)
            except OverflowError:return self.reply({"error":"capacity"},507)
            return self.reply({"id":ident,"cached":True,"validated_ledger":False})
        except (ValueError,TypeError,KeyError,AttributeError,RecursionError,OverflowError):self.reply({"error":"invalid candidate"},400)

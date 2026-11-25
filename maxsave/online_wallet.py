"""Online wallet using the original encrypted key and the new consensus."""
import json
import os
import sys
import time
from pathlib import Path
from threading import Lock
from secrets import token_urlsafe
from http.server import ThreadingHTTPServer
from .wallet_ui import Handler, WalletSession
from .local import _default_address
from .wallet import balance_for

ROOT=Path(__file__).resolve().parents[1]
ENGINE=ROOT/"engine-v2"
if str(ENGINE) not in sys.path:sys.path.insert(0,str(ENGINE))
import online_node as node
from pow_journal import ResearchJournal

def native_path():
    name="maxsave-rx-light.exe" if os.name=="nt" else "maxsave-rx-light"
    return ROOT/name

class OnlineSession(WalletSession):
    def __init__(self,key_directory):
        self.directory=key_directory
        self.wallet_path=key_directory/"wallet.pem"
        self.receive_only=False
        self.network="online"
        self.lock=Lock()
    def call(self,action,data,**kwargs):
        if action in ("create","open","password"):
            return self._call(action,data)
        if action!="status":
            raise ValueError("Transfer Online belum tersedia.")
        if not self.wallet_path.is_file():
            return {"wallet_exists":False,"network":"online"}
        try:address=_default_address(self.wallet_path)
        except ValueError:return {"wallet_exists":True,"needs_open":True,"network":"online"}
        result={"wallet_exists":True,"address":address,"network":"online","transfer_available":False,"miner_platform":"windows" if os.name=="nt" else "posix","recent_outputs":[]}
        status=node.api("status")
        if status.get("genesis")!=node.GENESIS.hex() or not status.get("database_ok"):
            raise ValueError("Identitas jaringan Online tidak cocok.")
        result["cloud_connected"]=True
        if not native_path().is_file() and status.get("cached_blocks")!=0:
            return dict(result,balance_verified=False,height=None)
        # Independent replay from the public transport; never read the old ledger.
        with node.Verifier(native_path()) as verify:
            with ResearchJournal(":memory:",node.GENESIS,node.GENESIS_TIME,node.INITIAL_TARGET,verify,pow_limit=node.POW_LIMIT) as db:
                node.sync(db,0)
                tip=db.chain.entries[db.chain.tip]
                bal=balance_for(address,tip)
                return dict(result,balance_verified=True,height=tip.height,spendable_next_block_atoms=str(bal.spendable_next_block),immature_atoms=str(bal.immature),last_block=tip.block_id.hex())

class OnlineHandler(Handler):
    def do_POST(self):
        from secrets import compare_digest
        if self.headers.get("Host")!=self.server.authority or self.headers.get("Origin")!="http://"+self.server.authority or not compare_digest(self.headers.get("X-MAXSAVE-Session",""),self.server.token):
            self._json(403,{"error":"Sesi wallet tidak valid."});return
        action=self.path[5:] if self.path.startswith("/api/") else ""
        if action not in ("status","sync","create","open","password"):
            self._json(400,{"error":"Transfer Online belum tersedia."});return
        try:
            size=int(self.headers.get("Content-Length","0"))
            if not 1<=size<=8192 or self.headers.get_content_type()!="application/json":raise ValueError("Permintaan tidak valid.")
            data=json.loads(self.rfile.read(size))
            if not isinstance(data,dict):raise ValueError("Permintaan tidak valid.")
            with self.server.session.lock:
                result={"sync":{"state":"connected"}} if action=="sync" else self.server.session.call(action,data)
            self._json(200,result)
        except Exception as exc:
            self._json(400,{"error":str(exc)})

def serve(directory,port):
    import webbrowser
    from threading import Thread
    with ThreadingHTTPServer(("127.0.0.1",port),OnlineHandler) as server:
        server.authority="127.0.0.1:"+str(server.server_port)
        server.token=token_urlsafe()
        server.session=OnlineSession(directory)
        url="http://"+server.authority+"/"
        print("MAXSAVE Online Wallet: "+url,flush=True)
        Thread(target=webbrowser.open_new_tab,args=(url,),daemon=True).start()
        server.serve_forever()

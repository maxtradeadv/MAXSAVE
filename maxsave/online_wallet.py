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

def ensure_native():
    import platform
    import hashlib
    import io
    import tempfile
    import urllib.request
    import zipfile
    target=native_path()
    if target.is_file():
        if os.name!="nt":target.chmod(target.stat().st_mode | 0o100)
        return target
    if platform.machine().lower() not in ("x86_64","amd64"):
        raise RuntimeError("Paket MAXSAVE untuk arsitektur ini belum tersedia.")
    packages={
        "Darwin":("macos-x64","7de89364fe3df3ab708f67709d715d085628a70115200662944c446704bf91ee"),
        "Linux":("linux-x64","828d5336ceb06808fcc20d8dca0e8720a84d05473892993199dc2ebc146a166e"),
        "Windows":("windows-x64","b0527d5c38d7267e1cc8c2f6ea924d786f2c652f3c94cac58becd28b11d3272e")}
    if platform.system() not in packages:raise RuntimeError("Sistem operasi belum didukung.")
    variant,digest=packages[platform.system()]
    url="https://github.com/maxtradeadv/MAXSAVE/releases/download/miner-ebc61d8d3d50/maxsave-engine-"+variant+".zip"
    print("Mengunduh engine MAXSAVE...",flush=True)
    with urllib.request.urlopen(url,timeout=60) as response:
        data=response.read(2_000_001)
    if len(data)>2_000_000 or hashlib.sha256(data).hexdigest()!=digest:
        raise RuntimeError("Paket engine MAXSAVE gagal verifikasi checksum.")
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        item=archive.getinfo(target.name)
        if item.file_size>5_000_000:raise RuntimeError("Ukuran engine tidak valid.")
        binary=archive.read(item)
    with tempfile.NamedTemporaryFile(dir=ROOT,delete=False) as tmp:
        temporary=Path(tmp.name)
        tmp.write(binary)
    try:
        if os.name!="nt":temporary.chmod(0o700)
        os.replace(str(temporary),str(target))
    finally:
        if temporary.exists():temporary.unlink()
    return target

class OnlineSession(WalletSession):
    def __init__(self,key_directory):
        self.directory=key_directory
        self.wallet_path=key_directory/"wallet.pem"
        self.receive_only=False
        self.network="online"
        self.lock=Lock()
        self.verifier=None
        self.journal=None
        self.cursor=0
    def close(self):
        if self.journal is not None:self.journal.close()
        if self.verifier is not None:self.verifier.close()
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
        if status.get("genesis")!=node.GENESIS.hex() or not status.get("database_ok") or status.get("emission_version")!=4:
            raise ValueError("Identitas atau versi jaringan Online tidak cocok.")
        result["cloud_connected"]=True
        # Reuse the verified chain across requests instead of rebuilding RandomX each poll.
        if self.journal is None:
            executable=ensure_native()
            self.verifier=node.Verifier(executable)
            self.journal=ResearchJournal(":memory:",node.GENESIS,node.GENESIS_TIME,node.INITIAL_TARGET,self.verifier,pow_limit=node.POW_LIMIT,check_same_thread=False)
        self.cursor=node.sync(self.journal,self.cursor)
        tip=self.journal.chain.entries[self.journal.chain.tip]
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
        try:server.serve_forever()
        finally:server.session.close()

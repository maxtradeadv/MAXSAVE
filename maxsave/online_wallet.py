"""Online wallet using the original encrypted key and the new consensus."""
import json
import os
import sys
import time
from pathlib import Path
from threading import Lock
from secrets import token_urlsafe
from http.server import ThreadingHTTPServer
from .wallet_ui import Handler, WalletSession, InsufficientSpendableBalance, InvalidWalletPassword
from .online_payments import Basket
from .public_mempool import broadcast
from .online_history import incoming_history, IncrementalHistory
from .local import _default_address, wallet_writer
from .network import default_data_dir
from .wallet import balance_for

ROOT=Path(__file__).resolve().parents[1]
ENGINE=ROOT/"engine-v2"
if str(ENGINE) not in sys.path:sys.path.insert(0,str(ENGINE))
import online_node as node
from pow_journal import ResearchJournal
from peer_v2 import PeerClient
import pow_chain_candidate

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
    if platform.machine().lower() not in ("x86_64","amd64"):
        raise RuntimeError("Paket MAXSAVE untuk arsitektur ini belum tersedia.")
    packages={
        "Darwin":("macos-x64","7de89364fe3df3ab708f67709d715d085628a70115200662944c446704bf91ee"),
        "Linux":("linux-x64","828d5336ceb06808fcc20d8dca0e8720a84d05473892993199dc2ebc146a166e"),
        "Windows":("windows-x64","b0527d5c38d7267e1cc8c2f6ea924d786f2c652f3c94cac58becd28b11d3272e")}
    if platform.system() not in packages:raise RuntimeError("Sistem operasi belum didukung.")
    variant,digest=packages[platform.system()]
    url="https://github.com/maxtradeadv/MAXSAVE/releases/download/miner-ebc61d8d3d50/maxsave-engine-"+variant+".zip"
    # Keep the pinned release archive, not a mutable local checksum sidecar.
    # A pre-existing executable alone is never accepted as proof of provenance.
    archive_path=target.with_name("maxsave-engine-"+variant+".verified.zip")
    def valid(data):
        return len(data)<=2_000_000 and hashlib.sha256(data).hexdigest()==digest
    # Cache is convenience only. Every source is checked against the code-pinned digest.
    shared=Path.home()/".cache"/"maxsave"/"native"/digest/archive_path.name
    def read_archive(path):
        try:
            if path.is_symlink() or not path.is_file():return b""
            with path.open("rb") as handle:return handle.read(2_000_001)
        except OSError:return b""
    def save_archive(path,data):
        path.parent.mkdir(parents=True,exist_ok=True,mode=0o700)
        with tempfile.NamedTemporaryFile(dir=path.parent,delete=False) as handle:
            temporary=Path(handle.name)
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        try:os.replace(str(temporary),str(path))
        finally:
            if temporary.exists():temporary.unlink()
    data=read_archive(archive_path)
    if not valid(data):
        for candidate in (shared,Path.home()/"Downloads"/("maxsave-engine-"+variant+".zip")):
            data=read_archive(candidate)
            if valid(data):
                print("Menggunakan paket engine MAXSAVE lokal terverifikasi.",flush=True)
                break
    if not valid(data):
        print("Mengunduh engine MAXSAVE...",flush=True)
        try:
            with urllib.request.urlopen(url,timeout=60) as response:
                data=response.read(2_000_001)
        except OSError as exc:
            raise RuntimeError("Engine tidak dapat diunduh. Simpan ZIP resmi di Downloads atau cache checkout; SHA-256 tetap wajib. "+str(exc)) from exc
        if not valid(data):
            raise RuntimeError("Paket engine MAXSAVE gagal verifikasi checksum.")
    if not valid(read_archive(archive_path)):save_archive(archive_path,data)
    # Shared cache failure must not prevent using a verified checkout.
    try:
        if not valid(read_archive(shared)):save_archive(shared,data)
    except OSError:
        print("Cache engine bersama tidak tersedia; menggunakan cache checkout.",flush=True)
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        item=archive.getinfo(target.name)
        if item.file_size>5_000_000:raise RuntimeError("Ukuran engine tidak valid.")
        binary=archive.read(item)
    if target.is_file() and not target.is_symlink():
        with target.open("rb") as handle:existing=handle.read(5_000_001)
        if existing==binary:
            if os.name!="nt":target.chmod(0o700)
            return target
    # Replace unexpected local bytes only with the independently pinned archive member.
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
    def __init__(self,key_directory,peer_urls=(),secure_resume=False,*,pq_wallet=False):
        from threading import Event
        self.peer_urls=tuple(peer_urls)
        self.secure_resume=secure_resume
        self.directory=Path(key_directory)
        self.pq_wallet = pq_wallet
        if pq_wallet:
            from .pq_wallet import WALLET_FILENAME, validate_address
            self.wallet_path = self.directory / WALLET_FILENAME
            self.validate_address = validate_address
        else:
            self.wallet_path = self.directory / "wallet.pem"
            self.validate_address = None
        self.receive_only=False
        self.network="online"
        self.lock=Lock()
        self.snapshot_lock=Lock()
        self.stop_event=Event()
        self.worker=None
        self.payment_lock=Lock()
        self.tip=None
        self.history=IncrementalHistory()
        self.verified_address=None
        self.authenticated_address=None
        self.verified_at=None
        self.basket=None
        self.snapshot={"sync_state":"waiting","sync_height":0,"sync_cursor":0}
        self.cache_path=self.directory/"online-wallet-balance-v2.json"
        self.journal_path=self.directory/"online-wallet-blocks-v2.sqlite3"

    def _wallet_address(self):
        return _default_address(self.wallet_path, validate_address=self.validate_address)

    def _balance(self, address, tip):
        return balance_for(address, tip, validate_address=self.validate_address)

    def _upgrade_active(self, address):
        activation = pow_chain_candidate.ONLINE_WALLET_ACTIVATION_HEIGHT
        return activation is not None and self._ready(address) and self.tip.height + 1 >= activation

    def unlock(self, password):
        if not self.pq_wallet:
            return super().unlock(password)
        if not isinstance(password, str) or not password:
            raise ValueError("Masukkan kata sandi wallet.")
        from .pq_wallet import SpendWallet, open_wallet
        try:
            return SpendWallet(open_wallet(self.directory, password.encode("utf-8")))
        except (ValueError, TypeError) as exc:
            raise InvalidWalletPassword("Wallet ML-DSA-65 tidak bisa dibuka. Periksa kata sandi dan dukungan cryptography.") from exc

    def close(self):
        self.stop_event.set()
        if self.worker is not None:
            self.worker.join(timeout=1)

    def _cached(self,address):
        try:
            data=json.loads(self.cache_path.read_text())
            if data.get("genesis")!=node.GENESIS.hex() or data.get("address")!=address:
                return {}
            for key in ("spendable_next_block_atoms","immature_atoms"):
                value=data[key]
                if not isinstance(value,str) or not value.isascii() or not value.isdecimal() or not 0<=int(value)<=node.CAP:
                    return {}
            if type(data.get("height")) is not int or data["height"]<0:
                return {}
            return {k:data[k] for k in ("spendable_next_block_atoms","immature_atoms","height","last_block")}
        except (OSError,ValueError,TypeError,KeyError):
            return {}

    def _update(self,**fields):
        with self.snapshot_lock:
            self.snapshot.update(fields)

    def _invalidate(self,**fields):
        # Same lock order as signing: no stale-ready race with sync invalidation.
        with self.payment_lock:
            self.verified_at=None
            self._update(balance_verified=False,**fields)

    def _ready(self,address):
        return (self.tip is not None and self.verified_address==address and
                self.verified_at is not None and time.monotonic()-self.verified_at<=20 and
                self.snapshot.get("balance_verified") is True and not self.stop_event.is_set())

    def _save_balance(self,address,tip,jobs):
        from tempfile import NamedTemporaryFile
        bal=self._balance(address,tip)
        fields=dict(spendable_next_block_atoms=str(bal.spendable_next_block),immature_atoms=str(bal.immature),
                    height=tip.height,last_block=tip.block_id.hex())
        # Only publish a completed, locally verified snapshot. Cache is display-only.
        with NamedTemporaryFile(mode="w",dir=self.directory,delete=False) as handle:
            temp=Path(handle.name)
            json.dump(dict(fields,address=address,genesis=node.GENESIS.hex()),handle)
            handle.flush()
            os.fsync(handle.fileno())
        try:
            os.replace(str(temp),str(self.cache_path))
        finally:
            if temp.exists():temp.unlink()
        self.tip=tip
        self.verified_address=address
        self.verified_at=time.monotonic()
        self._update(**fields,balance_verified=True,balance_cached=False,sync_state="connected",**self._payment_fields(jobs))

    def _sync_worker(self,address):
        import base64
        from pow_header_candidate import ResearchHeader
        from chainstate_store import runtime_checkpoint
        delay=2
        while not self.stop_event.is_set():
            try:
                native=ensure_native()
                with node.Verifier(native) as verifier:
                    self._invalidate(sync_state="replaying")
                    with wallet_writer(self.directory,timeout=5,lock_name="online-wallet-chain.sqlite3"), ResearchJournal(self.journal_path,node.GENESIS,node.GENESIS_TIME,node.INITIAL_TARGET,verifier,pow_limit=node.POW_LIMIT,disk_index=True,checkpoint=runtime_checkpoint(self.directory/"wallet-chainstate",native,self.secure_resume),checkpoint_interval=32 if self.secure_resume else 0) as journal:
                        # Cursor is stored only after durable, fully verified acceptance.
                        with journal.db:
                            journal.db.execute("CREATE TABLE IF NOT EXISTS wallet_relay_cursor (id INTEGER PRIMARY KEY CHECK(id=1), seq INTEGER NOT NULL)")
                            journal.db.execute("INSERT OR IGNORE INTO wallet_relay_cursor VALUES (1,0)")
                        cursor=journal.db.execute("SELECT seq FROM wallet_relay_cursor WHERE id=1").fetchone()[0]
                        self._update(sync_height=journal.chain.entries[journal.chain.tip].height,sync_cursor=cursor)
                        peers=PeerClient(self.peer_urls,node.GENESIS) if self.peer_urls else None
                        while not self.stop_event.is_set():
                            if peers is not None:
                                self._invalidate(sync_state="syncing")
                                if not peers.sync(journal,int(time.time())):
                                    if self.stop_event.wait(2):return
                                    continue
                                self._update(sync_height=journal.chain.entries[journal.chain.tip].height)
                            else:
                                status=node.api("status")
                                if status.get("genesis")!=node.GENESIS.hex() or status.get("database_ok") is not True or status.get("token_required") is not False or status.get("emission_version")!=4:
                                    raise ValueError("Identitas jaringan Online tidak cocok.")
                                self._invalidate(sync_state="syncing",sync_total=status.get("cached_blocks"))
                                while not self.stop_event.is_set():
                                    rows=node.api("blocks?after="+str(cursor))["blocks"]
                                    if not isinstance(rows,list) or len(rows)>8:raise ValueError("Halaman blok relay tidak valid.")
                                    if not rows:break
                                    for row in rows:
                                        if self.stop_event.is_set():return
                                        if type(row["seq"]) is not int or row["seq"]<=cursor:
                                            raise ValueError("Cursor relay tidak valid.")
                                        if row["seq"]!=cursor+1:raise ValueError("Riwayat relay tidak lengkap; sinkronisasi dihentikan.")
                                        if not isinstance(row.get("data"),str) or len(row["data"])>87600:raise ValueError("Ukuran blok relay tidak valid.")
                                        raw=base64.b64decode(row["data"],validate=True)
                                        if ResearchHeader.decode(raw[:120]).block_id.hex()!=row["id"]:
                                            raise ValueError("Identitas blok relay tidak cocok.")
                                        journal.accept(raw[:120],raw[120:],local_time=int(time.time()))
                                        with journal.db:
                                            journal.db.execute("UPDATE wallet_relay_cursor SET seq=? WHERE id=1",(row["seq"],))
                                        cursor=row["seq"]
                                        self._update(sync_height=journal.chain.entries[journal.chain.tip].height,sync_cursor=cursor)
                            if self.stop_event.is_set():return
                            with self.payment_lock:
                                if self._wallet_address()!=address:raise ValueError("Identitas wallet berubah; buka ulang wallet.")
                                jobs=self.basket.reconcile(address,journal.chain,journal,node.GENESIS)
                                self._save_balance(address,journal.chain.entries[journal.chain.tip],jobs)
                                self._update(recent_outputs=self.history.refresh(address,journal.chain,journal,node.GENESIS))
                            # Retry durable signed packages even with no local miner.
                            # Relay failures are not payment failures and never release funds.
                            relay_error = None
                            for job, package in jobs:
                                if job["state"] != "queued" or not package:
                                    continue
                                try:
                                    if peers is None:broadcast(node.api, package, node.GENESIS)
                                    elif not peers.publish_package(package):raise ValueError("No peer acknowledged signed package")
                                except Exception as exc:
                                    relay_error = str(exc)
                            self._update(mempool_relay_error=relay_error)
                            delay=2
                            if self.stop_event.wait(5):return
            except Exception as exc:
                self._invalidate(sync_state="retrying",sync_error=str(exc))
                if self.stop_event.wait(delay):return
                delay=min(delay*2,60)

    def _payment_fields(self,rows):
        jobs=[j for j,_ in rows]
        pending=next((j for j in reversed(jobs) if j["state"]=="queued"),None)
        return dict(send_job=pending or (jobs[-1] if jobs else None),
                    reserved_transfer_atoms=str(sum(int(j["atoms"]) for j in jobs if j["state"]=="queued")) if pending else None,
                    payment_receipts=[j for j in jobs if j["state"]=="succeeded"],
                    failed_payments=[j for j in jobs if j["state"]=="failed"],
                    reorged_payments=[j for j in jobs if j["state"]=="reorged"])

    def _wallet_status(self,address):
        # The caller holds payment_lock so the balance and reservation share a snapshot.
        with self.snapshot_lock:
            snapshot=dict(self.snapshot)
        if not self._ready(address):
            snapshot["balance_verified"]=False
            snapshot["balance_cached"]=bool(snapshot.get("spendable_next_block_atoms") is not None)
        if snapshot.get("reserved_transfer_atoms") and snapshot.get("spendable_next_block_atoms") is not None:
            snapshot["available_after_reservation_atoms"]=str(max(0,int(snapshot["spendable_next_block_atoms"])-int(snapshot["reserved_transfer_atoms"])))
        directory=self.directory.resolve()
        if directory!=default_data_dir("discovery").resolve():
            snapshot["miner_data_dir"]=str(directory)
        upgrade_active = self._upgrade_active(address)
        return dict(snapshot,wallet_exists=True,address=address,network="online",
                    transfer_available=bool(snapshot.get("balance_verified")) and (not self.pq_wallet or upgrade_active),
                    hashed_recipients_enabled=upgrade_active,
                    pq_wallet=self.pq_wallet, wallet_file=self.wallet_path.name,
                    miner_platform="windows" if os.name=="nt" else "posix")

    def call(self,action,data,**kwargs):
        from threading import Thread
        if action in ("create","open","password"):
            from .local import create_wallet, _save_address, change_wallet_password
            with wallet_writer(self.directory,timeout=5,lock_name="online-wallet-key.sqlite3"):
                if action=="create":
                    password=data.get("password")
                    if not isinstance(password,str) or not password or password!=data.get("confirmation"):
                        raise ValueError("Kata sandi wallet tidak valid.")
                    if self.pq_wallet:
                        from .pq_wallet import SpendWallet, create_wallet as create_pq
                        wallet = SpendWallet(create_pq(self.directory, password.encode()))
                    else:
                        wallet=create_wallet(self.wallet_path,password.encode())
                elif action=="open":
                    wallet=self.unlock(data.get("password"))
                else:
                    current,replacement=data.get("password"),data.get("replacement")
                    if not isinstance(current,str) or not isinstance(replacement,str) or replacement!=data.get("confirmation"):
                        raise ValueError("Kata sandi baru tidak valid.")
                    if self.pq_wallet:
                        from .pq_wallet import change_wallet_password as change_pq_password
                        wallet = change_pq_password(self.directory, current.encode(), replacement.encode())
                    else:
                        wallet=change_wallet_password(self.wallet_path,current.encode(),replacement.encode())
                if self.authenticated_address is not None and wallet.address!=self.authenticated_address:
                    self._invalidate(sync_state="identity_changed")
                    raise ValueError("Identitas wallet berubah; restart wallet.")
                _save_address(self.wallet_path,wallet.address)
                self.authenticated_address=wallet.address
                del wallet
            if action=="password":return {"password_changed":True}
            return self.call("status",{})
        if action in ("send-queue","send-status"):
            address=self._wallet_address()
            if address!=self.authenticated_address:raise ValueError("Buka wallet dengan kata sandi terlebih dahulu.")
            with self.payment_lock:
                if self.basket is None:self.basket=Basket(self.directory/"online-payments-v2.sqlite3")
                if action=="send-status":
                    rows=self.basket.rows(address)
                    rid=data.get("request_id")
                    job=next((j for j,_ in reversed(rows) if rid is None or j["request_id"]==rid),None)
                    result={"send_job":job}
                    if job is not None and job["state"]!="queued":
                        result["wallet_status"]=self._wallet_status(address)
                    return result
                if not self._ready(address):raise ValueError("Tunggu saldo selesai diverifikasi.")
                if self.pq_wallet and not self._upgrade_active(address):
                    raise ValueError("Alamat versi 2 belum aktif pada rantai yang terverifikasi.")
                amount=data.get("atoms")
                if not isinstance(amount,str) or not 1<=len(amount)<=16 or not amount.isascii() or not amount.isdecimal() or not 0<int(amount)<=node.CAP:
                    raise ValueError("Jumlah MSV tidak valid.")
                atoms=int(amount)
                rows=self.basket.rows(address)
                previous=next((j for j,_ in rows if j["request_id"]==data.get("request_id")),None)
                if previous is None:
                    reserved=sum(int(j["atoms"]) for j,_ in rows if j["state"]=="queued")
                    available=max(0,self._balance(address,self.tip).spendable_next_block-reserved)
                    if atoms>available:raise InsufficientSpendableBalance(available,atoms)
                # Bind signing key to displayed address; public metadata is not authority.
                with wallet_writer(self.directory,timeout=5,lock_name="online-wallet-key.sqlite3"):
                    wallet=self.unlock(data.get("password"))
                    if wallet.address!=address or not self._ready(wallet.address):
                        raise ValueError("Identitas atau saldo wallet berubah. Sinkronkan ulang.")
                    job=self.basket.submit(
                        wallet,self.tip,data.get("recipient"),atoms,data.get("request_id"),node.GENESIS,
                        activation_height=pow_chain_candidate.ONLINE_WALLET_ACTIVATION_HEIGHT,
                    )
                    del wallet
                self._update(**self._payment_fields(self.basket.rows(address)))
                return {"send_job":job,"wallet_status":self._wallet_status(address)}
        if action!="status":
            raise ValueError("Operasi Online belum tersedia.")
        scheme = {"pq_wallet": self.pq_wallet, "wallet_file": self.wallet_path.name}
        if not self.wallet_path.is_file():
            return {"wallet_exists":False,"network":"online",**scheme}
        try:address=self._wallet_address()
        except ValueError:return {"wallet_exists":True,"needs_open":True,"network":"online",**scheme}
        if address!=self.authenticated_address:
            return {"wallet_exists":True,"needs_open":True,"network":"online","transfer_available":False,**scheme}
        if self.worker is None:
            if self.basket is None:self.basket=Basket(self.directory/"online-payments-v2.sqlite3")
            cached=self._cached(address)
            self._update(**cached,balance_verified=False,balance_cached=bool(cached),**self._payment_fields(self.basket.rows(address)))
            self.worker=Thread(target=self._sync_worker,args=(address,),daemon=True)
            self.worker.start()
        with self.payment_lock:
            return self._wallet_status(address)

class OnlineHandler(Handler):
    def do_POST(self):
        from secrets import compare_digest
        if self.headers.get("Host")!=self.server.authority or self.headers.get("Origin")!="http://"+self.server.authority or not compare_digest(self.headers.get("X-MAXSAVE-Session",""),self.server.token):
            self._json(403,{"error":"Sesi wallet tidak valid."});return
        action=self.path[5:] if self.path.startswith("/api/") else ""
        if action not in ("status","sync","create","open","password","send-queue","send-status"):
            self._json(400,{"error":"Transfer Online belum tersedia."});return
        try:
            size=int(self.headers.get("Content-Length","0"))
            if not 1<=size<=8192 or self.headers.get_content_type()!="application/json":raise ValueError("Permintaan tidak valid.")
            data=json.loads(self.rfile.read(size))
            if not isinstance(data,dict):raise ValueError("Permintaan tidak valid.")
            with self.server.session.lock:
                result={"sync":{"state":"connected"}} if action=="sync" else self.server.session.call(action,data)
            self._json(202 if action=="send-queue" else 200,result)
        except InsufficientSpendableBalance as exc:
            self._json(400,{"code":"insufficient_spendable_balance","error":str(exc),"available_atoms":exc.available,"requested_atoms":exc.requested})
        except InvalidWalletPassword as exc:
            self._json(400,{"code":"invalid_wallet_password","error":str(exc)})
        except Exception as exc:
            self._json(400,{"error":str(exc)})

def serve(directory,port,peer_urls=(),secure_resume=False,*,pq_wallet=False):
    import webbrowser
    from threading import Thread
    with ThreadingHTTPServer(("127.0.0.1",port),OnlineHandler) as server:
        server.authority="127.0.0.1:"+str(server.server_port)
        server.token=token_urlsafe()
        server.session=OnlineSession(directory,peer_urls=peer_urls,secure_resume=secure_resume,pq_wallet=pq_wallet)
        url="http://"+server.authority+"/"
        print("MAXSAVE Online Wallet: "+url,flush=True)
        Thread(target=webbrowser.open_new_tab,args=(url,),daemon=True).start()
        try:server.serve_forever()
        finally:server.session.close()

"""MAXSAVE Online: public HTTPS mining with native RandomX verification."""
import subprocess
import argparse,base64,json,time,urllib.request,urllib.error,sys,os
from contextlib import ExitStack
from datetime import datetime
from collections import deque
from pathlib import Path
from hashlib import sha256
if not getattr(sys,"frozen",False):sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from pow_header_candidate import ResearchHeader
from pow_journal import ResearchJournal
from peer_v2 import PeerClient, PUBLIC_BACKUP_URL, MAX_PAGE, blocks_route, page_limit
from peer_discovery import bootstrap_peers, CommunityDiscovery
from randomx_native_session import NativeSession, RECOVERABLE_NATIVE_ERRORS
from mining_scheduler import MiningScheduler
from maxsave.ledger import encode_payload
from maxsave.local import wallet_writer, MINER_LOGO, MINER_INTRO, _format_msv
from maxsave.wallet import balance_for
from maxsave.online_payments import Basket
from maxsave.public_mempool import validated_packages
from maxsave.network import default_data_dir
from maxsave.annual_emission import annual_progress, CAP, HORIZON_SECONDS
from maxsave.signing import decode_hex

GENESIS=sha256(b"MAXSAVE-v2-public-preview:randomx-v2:annual-2pct:60s").digest()
GENESIS_TIME=1795564800
INITIAL_TARGET=(1<<242)-1
POW_LIMIT=(1<<248)-1
URL="https://coin.maxsave.workers.dev/api/v2/"
RETRYABLE_HTTP_ERRORS=(408,429,500,502,503,504)

def coin_at_capacity(status):
    limit = status.get("cache_limit")
    count = status.get("cached_blocks")
    return type(limit) is int and type(count) is int and count >= limit

def api(path,body=None,*,retry=False):
    data=None if body is None else json.dumps(body,separators=(",",":")).encode()
    req=urllib.request.Request(URL+path,data=data,headers={"User-Agent":"MAXSAVE-Node/2.0","Accept":"application/json","Content-Type":"application/json"})
    delay=2
    while True:
        try:
            with urllib.request.urlopen(req,timeout=15) as res:
                result=json.loads(res.read(800000))
            if delay!=2:print("[net] connected again",flush=True)
            return result
        except urllib.error.HTTPError as exc:
            if not retry or exc.code not in RETRYABLE_HTTP_ERRORS:raise
            error=str(exc)
        except (OSError,urllib.error.URLError) as exc:
            if not retry:raise
            error=str(exc)
        print(f"[{datetime.now():%Y-%m-%d %H:%M:%S}] net   connection lost · {error} · retry in {delay}s",flush=True)
        time.sleep(delay)
        delay=min(delay*2,60)

class Verifier:
    def __init__(self,exe,proof_cache=None):self.exe=exe;self.session=None;self.proof_cache=proof_cache
    def __call__(self,key,raw):
        if self.proof_cache is not None:return self.proof_cache.resolve(key,raw,self._native_digest)
        return self._native_digest(key,raw)
    def _native_digest(self,key,raw):
        # A timed-out pipe cannot safely be reused: a late digest could be
        # mistaken for the next request. Retry the identical proof in a new
        # native process, before the journal or sync cursor advances.
        delay=2
        while True:
            try:
                if self.session is None or self.session.key!=key:
                    self.close()
                    self.session=NativeSession(self.exe,key,hash_timeout=120)
                digest=self.session(key,raw)
                if delay!=2:
                    print("[cpu] RandomX verifier recovered",flush=True)
                return digest
            except (TimeoutError,BrokenPipeError,ConnectionResetError,subprocess.TimeoutExpired) as exc:
                if isinstance(exc,subprocess.TimeoutExpired) and self.session is None:
                    raise
                self.close()
                print(f"[cpu] RandomX verifier interrupted · retry in {delay}s",flush=True)
                time.sleep(delay)
                delay=min(delay*2,60)
            except RuntimeError as exc:
                if str(exc) not in ("native session ended","native session closed"):
                    raise
                self.close()
                print(f"[cpu] RandomX verifier session ended · retry in {delay}s",flush=True)
                time.sleep(delay)
                delay=min(delay*2,60)
    def close(self):
        # Keep the session and memory reservation until child exit is confirmed.
        delay=2
        while self.session is not None:
            try:
                self.session.close()
            except subprocess.TimeoutExpired:
                print(f"[cpu] Waiting for RandomX verifier exit · retry in {delay}s",flush=True)
                time.sleep(delay)
                delay=min(delay*2,60)
            else:
                self.session=None
    def __enter__(self):return self
    def __exit__(self,*args):
        self.close()
        if self.proof_cache is not None:self.proof_cache.close()

class CloudMinerRelay(PeerClient):
    """Use bounded requests and the durable outbox with the legacy relay's page format."""

    def __init__(self, url, *, cache_path=None):
        super().__init__((url, PUBLIC_BACKUP_URL), GENESIS, timeout=3)
        self.url = self.urls[0]
        self.cached_blocks = set()
        self.coin_checked = False
        self.coin_contiguous = True
        self.backup_active = False
        self.backup_ready = False
        self.next_comparison = 0
        self.next_probe = 0
        self.probe_index = 0
        self.coin_full = False
        self.discovery = CommunityDiscovery(GENESIS, cache_path=cache_path)
        self.community = None
        self.community_url = None

    def get(self, path):
        try:
            return self.request(self.url, path)
        except urllib.error.HTTPError as exc:
            if exc.code not in RETRYABLE_HTTP_ERRORS:
                raise
            return None
        except OSError:
            return None

    def sync(self, journal, now):
        self.community = self.discovery.poll()
        if self.community and time.monotonic() >= self.next_probe:
            policy = self.discovery.policy
            self.next_probe = time.monotonic() + (600 if policy.concentrated else 1800)
            urls = self.community.urls
            url = urls[self.probe_index % len(urls)]
            self.probe_index += 1
            # A locator page goes through journal.accept. No cursor, votes or remote work.
            if not policy.blocked(url):
                try:
                    entry = self.community.sync_branch(journal, url, now)
                    if entry is not None:
                        policy.validated(url, entry, journal.chain._header_entry(journal.chain.tip))
                except (OSError, ValueError, KeyError, TypeError, AttributeError, RecursionError):
                    pass
        try:
            primary_ready = self.sync_coin(journal)
        except (OSError, ValueError, KeyError, TypeError):
            primary_ready = False
        saved_backup = journal.load_peer_progress(PUBLIC_BACKUP_URL)
        self.backup_active = self.backup_active or not primary_ready or self.coin_full or saved_backup is not None
        if not self.backup_active:
            # A responsive Coin can still lack the strongest verified branch.
            # Bound secondary probes while the two sources agree.
            if now < self.next_comparison:
                return primary_ready
            self.next_comparison = now + 30
            try:
                status = self.request(PUBLIC_BACKUP_URL, "status")
                if (status.get("genesis") != GENESIS.hex() or status.get("database_ok") is not True
                        or status.get("emission_version") != 4 or status.get("local_tip") == journal.chain.tip.hex()):
                    return primary_ready
            except (OSError, ValueError, TypeError, AttributeError):
                return primary_ready
            # The advertised tip only triggers the existing validated peer sync.
            self.backup_active = True

        backup_ready = (bool(super().sync(journal, now, only=PUBLIC_BACKUP_URL))
                        and PUBLIC_BACKUP_URL in self.verified_tips)
        if backup_ready and not self.backup_ready:
            self.enqueue_peer_gap(journal, self.verified_tips[PUBLIC_BACKUP_URL])
            print("[net] iMac backup · verified relay synchronized", flush=True)
        self.backup_ready = backup_ready
        if (primary_ready and not self.coin_full) or backup_ready:
            self.community_url = None
            return True
        previous = self.community_url
        self.community_url = None
        if self.community and self.community.sync(journal, now):
            self.community_url = max(self.community.verified_tips, default=None,
                key=lambda u: journal.chain._header_entry(self.community.verified_tips[u]).cumulative_work)
        if self.community_url and previous != self.community_url:
            self.enqueue_peer_gap(journal, self.community.verified_tips[self.community_url])
            print(f"[net] Community backup · verified relay {self.community_url}", flush=True)
        return self.community_url is not None

    @staticmethod
    def enqueue_peer_gap(journal, common):
        # A native relay may be missing locally verified blocks from before the outage.
        active = journal.chain.active_path()
        active_ids = set(active)
        while common != GENESIS and common not in active_ids:
            common = journal.chain._header_entry(common).parent
        if common != journal.chain.tip:
            start = 0 if common == GENESIS else active.index(common) + 1
            journal.enqueue_deliveries(active[start:])

    def flush_deliveries(self, journal):
        # At capacity Coin is read-only. Require the exact block acknowledgement
        # from the synchronized configured backup, never a capacity report alone.
        if self.coin_full and self.backup_ready:
            super().flush_deliveries(journal, only=PUBLIC_BACKUP_URL)
            return
        backup_seen = self.backup_ready or journal.load_peer_progress(PUBLIC_BACKUP_URL) is not None
        super().flush_deliveries(journal, only=None if backup_seen else self.url,
                                 finalize=self.community_url is None)
        if self.community_url:
            self.community.flush_deliveries(journal, only=self.community_url, finalize=False)
            official = self.urls if backup_seen else (self.url,)
            journal.finish_peer_deliveries((*official, self.community_url))
        if journal.pending_peer_delivery(self.url, limit=1):
            # The relay can still serve reads when writes hit their own quota.
            self.backup_active = True

    def packages(self):
        if self.community_url:
            return self.community.packages(only=self.community_url)
        return super().packages(only=None if self.backup_ready else self.url)

    def prepare_verified_gateway(self, journal, url, status):
        if url != PUBLIC_BACKUP_URL or url in self.resumed or journal.checkpoint is None:
            return
        from release_checkpoint import BACKUP_SEQUENCE, read_release, matches, install
        count = status.get("journal_sequence")
        saved = journal.load_peer_progress(url)
        if type(count) is not int or count < BACKUP_SEQUENCE or (saved and saved[0] >= BACKUP_SEQUENCE):
            return
        release = read_release(GENESIS)
        if release is None:
            return
        rows = self.request(url, "blocks?after=" + str(BACKUP_SEQUENCE-1)).get("blocks")
        index = release["backupOrder"][-1]
        if (isinstance(rows, list) and 0 < len(rows) <= MAX_PAGE and matches(release, rows[0], BACKUP_SEQUENCE, index)
                and install(journal, release)):
            ident = bytes.fromhex(release["entries"][index][0])
            journal.save_peer_progress(url, BACKUP_SEQUENCE, ident)
            self.cursors[url] = BACKUP_SEQUENCE
            self.resumed.add(url)
            print(f"[net] MAXSAVE release checkpoint · backup sequence {BACKUP_SEQUENCE:,}", flush=True)
            return rows[1:]

    def resume_coin(self, journal, count):
        """Return unverified rows after a matching boundary, or None on outage."""
        saved = journal.coin_prefix(self.url)
        from release_checkpoint import COIN_SEQUENCE, read_release, matches, install
        if (self.url == URL and journal.checkpoint is not None and type(count) is int
                and count >= COIN_SEQUENCE and (saved is None or saved[0] < COIN_SEQUENCE)):
            release = read_release(GENESIS)
            if release is not None:
                page = self.get("blocks?after=" + str(COIN_SEQUENCE - 1))
                if page is None:
                    return None
                rows = page.get("blocks")
                if (isinstance(rows, list) and 0 < len(rows) <= MAX_PAGE and matches(release, rows[0], COIN_SEQUENCE, COIN_SEQUENCE-1)
                        and install(journal, release, self.url)):
                    self.cursors[self.url] = COIN_SEQUENCE
                    self.cached_blocks = {bytes.fromhex(row[0]) for row in release["entries"][:COIN_SEQUENCE]}
                    self.coin_checked = True
                    print(f"[net] MAXSAVE release checkpoint · Coin sequence {COIN_SEQUENCE:,}", flush=True)
                    return rows[1:]
        if saved is not None:
            seq, ident, raw, known = saved
            if type(count) is not int or count >= seq:
                page = self.get("blocks?after=" + str(seq - 1))
                if page is None:
                    return None  # Temporary outage. Keep the last good prefix.
                rows = page.get("blocks")
                if not isinstance(rows,list) or len(rows)>MAX_PAGE:
                    raise ValueError("invalid Coin boundary page")
                row = rows[0] if rows else None
                if (isinstance(row, dict) and type(row.get("seq")) is int and row["seq"] == seq
                        and row.get("id") == ident.hex()
                        and row.get("parent") == ResearchHeader.decode(raw[:120]).parent.hex()
                        and row.get("data") == base64.b64encode(raw).decode("ascii")):
                    self.cursors[self.url] = seq
                    self.cached_blocks = known
                    self.coin_checked = True
                    print(f"[net] Coin relay resume · verified sequence {seq:,}", flush=True)
                    return rows[1:]
        journal.reset_coin_prefix(self.url)
        self.cursors[self.url] = 0
        self.cached_blocks = set()
        self.coin_contiguous = self.coin_checked = True
        return []

    def sync_coin(self, journal):
        status = self.get("status")
        if status is None:
            return False
        if (status.get("genesis") != GENESIS.hex() or status.get("database_ok") is not True
                or status.get("token_required") is not False or status.get("emission_version") != 4):
            raise ValueError("MAXSAVE Online cloud unavailable or wrong network")
        self.coin_full = coin_at_capacity(status)
        count = status.get("cached_blocks")
        pending = []
        if not self.coin_checked or (type(count) is int and count < self.cursors[self.url]):
            pending = self.resume_coin(journal, count)
            if pending is None:
                return False
        next_report = time.monotonic() + 5
        while True:
            limit = page_limit(status,count,self.cursors[self.url])
            try:
                if pending:
                    page, pending = {"blocks": pending}, []
                else:
                    page = self.get(blocks_route(self.cursors[self.url],limit))
            except urllib.error.HTTPError as error:
                if limit==MAX_PAGE or error.code!=400:raise
                status=dict(status,block_page_limit=MAX_PAGE)
                continue
            if page is None:
                return False
            rows = page["blocks"]
            if not isinstance(rows, list) or len(rows) > limit:
                raise ValueError("invalid Coin relay page")
            if not rows:
                break
            verified = []
            expected = self.cursors[self.url] + 1
            for row in rows:
                if not isinstance(row, dict) or row.get("seq") != expected:
                    raise ValueError("Coin relay sequence gap")
                expected += 1
                if type(row["seq"]) is not int or not 0 < row["seq"] < 1 << 63:
                    raise ValueError("invalid cloud cursor")
                raw = base64.b64decode(row["data"], validate=True)
                header = ResearchHeader.decode(raw[:120])
                if row["id"] != header.block_id.hex() or row.get("parent", header.parent.hex()) != header.parent.hex():
                    raise ValueError("Coin relay identity mismatch")
                try:
                    entry = journal.accept(raw[:120], raw[120:], local_time=int(time.time()))
                except ValueError:
                    # This relay can cache candidates that fail local consensus checks.
                    # A future block might become valid on the next startup.
                    self.coin_contiguous = False
                    print("Rejected cloud candidate", row["id"], flush=True)
                else:
                    if self.coin_contiguous:
                        verified.append((row["seq"], entry.block_id))
                    if self.cached_blocks is not None:
                        self.cached_blocks.add(entry.block_id)
            if verified:
                journal.record_coin_page(self.url, verified)
            self.cursors[self.url] = rows[-1]["seq"]
            now = time.monotonic()
            if self.cached_blocks is not None and now >= next_report:
                print(f"[net] relay replay · processed sequence {self.cursors[self.url]:,}", flush=True)
                next_report = now + 5

        if self.cached_blocks is not None:
            # Older miners wrote the block before posting it, without an outbox.
            # Queue missing active blocks once, after reading the relay archive.
            journal.enqueue_deliveries(
                block_id for block_id in journal.chain.active_path()
                if block_id not in self.cached_blocks
            )
            self.cached_blocks = None
        return True

def terminal_log(kind, message, paint):
    codes = {"net":"97;44", "miner":"97;45", "cpu":"30;42", "error":"97;41", "bg":"30;46"}
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S.%f")[:-3]
    label = paint(kind.ljust(5), codes.get(kind, "0"))
    print(f"[{timestamp}] {label} {message}", flush=True)


def main():
    # Optional telemetry belongs to this invocation, not the interpreter lifetime.
    with ExitStack() as telemetry_resources:
        return _main(telemetry_resources)

def _main(telemetry_resources):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--native",required=True)
    p.add_argument("--address",required=True)
    p.add_argument("--data-dir",type=Path,default=Path.home()/".maxsave-online")
    p.add_argument("--threads",type=int,choices=range(1,5),default=2)
    p.add_argument("--background-verify",action="store_true",help="Audit the active history (automatic for mining with secure resume) in a separate throttled RandomX light session")
    p.add_argument("--light",action="store_true")
    p.add_argument("--wallet-data-dir",type=Path,default=default_data_dir("discovery"))
    p.add_argument("--peer",action="append",default=[],help="Configured independent peer API URL; repeat for failover")
    p.add_argument("--no-cloudflare",action="store_true",help="Use configured peers only (experimental)")
    p.add_argument("--peer-seeds",type=Path,help="Operator-managed JSON endpoint list")
    resume = p.add_mutually_exclusive_group()
    resume.add_argument("--secure-resume",dest="secure_resume",action="store_true",default=None,help="Require the authenticated local checkpoint cache")
    resume.add_argument("--no-secure-resume",dest="secure_resume",action="store_false",help="Replay local history without the authenticated checkpoint cache")
    p.add_argument("--verified-proof-cache",action="store_true",help="Experimental local HMAC proof cache; full consensus replay still required")
    p.add_argument("--serve-peer",type=int,help="Serve independent peer API from the miner journal on loopback port")
    p.add_argument("--resume-offline",action="store_true",help="Resume a nonempty independently replayed journal without initial peer availability; rewards provisional")
    p.add_argument("--cloud-gateway",action="store_true",help="Explicitly include legacy Cloudflare gateway alongside configured peers")
    a=p.parse_args()
    if a.cloud_gateway and a.no_cloudflare:p.error("conflicting gateway options")
    if a.resume_offline and not a.no_cloudflare:p.error("--resume-offline requires --no-cloudflare")
    if a.serve_peer is not None and (not 1024<=a.serve_peer<=65535 or not a.no_cloudflare):p.error("--serve-peer requires --no-cloudflare and a valid port")
    urls=bootstrap_peers(a.peer,a.peer_seeds,data_dir=a.wallet_data_dir,cloud_gateway=URL,include_gateway=a.cloud_gateway)
    independent=bool(urls) and URL not in urls
    if a.resume_offline or a.serve_peer is not None:
        if not independent:p.error("independent peer configuration required")
    if a.no_cloudflare and not urls:p.error("--no-cloudflare requires configured peers")
    if a.serve_peer is not None:
        from urllib.parse import urlsplit
        if any(urlsplit(u).hostname in ("127.0.0.1","localhost","::1") and urlsplit(u).port==a.serve_peer for u in urls):p.error("cannot configure own listener as peer")
    cloud=not urls
    peers=CloudMinerRelay(URL,cache_path=a.data_dir/"peer-discovered-v2.json") if cloud else PeerClient(urls,GENESIS)
    decode_hex(a.address,32)
    synchronized_once=False
    offline=False
    next_peer_poll=0.0
    listener=None
    audit=None
    def service_peer():
        if listener is not None:listener.handle_request()
    def sync_network(db):
        nonlocal synchronized_once,offline,next_peer_poll,remote_packages
        if audit:audit.check()
        service_peer()
        if synchronized_once and time.monotonic()<next_peer_poll:return
        # Initial bootstrap must complete. After that, keep mining the validated
        # local tip during partitions; the normal cumulative-work rule resolves forks.
        while not peers.sync(db,int(time.time())):
            if synchronized_once:
                if not offline:print("[net] peer unavailable · mining verified local branch; rewards provisional",flush=True)
                offline=True
                remote_packages=[]
                next_peer_poll=time.monotonic()+5
                return
            print("[net] initial peer synchronization pending",flush=True)
            for _ in range(50):
                service_peer()
                time.sleep(0.1)
        if offline:print("[net] peer recovered · reconciled local branch",flush=True)
        synchronized_once=True
        offline=False
        next_peer_poll=time.monotonic()+5
        if audit:audit.check()
        peers.flush_deliveries(db)
    def publish_network(db):
        if offline:return
        # Oldest pending ancestor first; durable journal preserves unacknowledged blocks.
        if audit:audit.check()
        peers.flush_deliveries(db)
        if db.pending_delivery(limit=1):
            print("[net] block durable locally; awaiting remaining peer delivery",flush=True)
    a.data_dir.mkdir(parents=True,exist_ok=True,mode=0o700)
    color=sys.stdout.isatty() and "NO_COLOR" not in os.environ and os.getenv("TERM")!="dumb" and (os.name!="nt" or "WT_SESSION" in os.environ)
    def paint(value,code):
        return "\033["+code+"m"+value+"\033[0m" if color else value
    print(paint(MINER_LOGO.strip("\n"),"1;33"))
    print(MINER_INTRO)
    print("Miner CPU · MAXSAVE Online · "+a.address+" · Ctrl+C untuk berhenti")
    def log(kind,message):
        terminal_log(kind, message, paint)
    mining_retry_delay=2
    def retry_mining(error):
        nonlocal mining_retry_delay
        log("cpu",f"RandomX mining interrupted · {error} · retry in {mining_retry_delay}s")
        time.sleep(mining_retry_delay)
        mining_retry_delay=min(mining_retry_delay*2,60)
    last_replay_report=0.0
    def report_replay(sequence):
        nonlocal last_replay_report
        now=time.monotonic()
        if now-last_replay_report>=5:
            log("net",f"local journal replay · verified sequence {sequence:,}")
            last_replay_report=now
    log("net",("gateway "+paint("coin.maxsave.workers.dev","36") if cloud else "configured peer mode")+" · MAXSAVE Online")
    log("cpu",f"threads {a.threads} · "+("light" if a.light else "fast")+" · RandomX")
    samples=deque()
    peak=0.0
    last_report=time.monotonic()
    started=last_report
    total_hashes=0
    telemetry_reporter=None
    try:
        if not getattr(sys,"frozen",False):sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"research/mobile-miner"))
        from public_telemetry_runtime import create_reporter
        telemetry_reporter=create_reporter(a.data_dir,allow_cloudflare=not a.no_cloudflare,wallet=a.address)
        if telemetry_reporter is not None:
            telemetry_resources.callback(telemetry_reporter.close)
            log("net","public mining monitor reporter ready · pseudonymous device identity")
    except Exception:
        log("net","public mining monitor unavailable · mining unaffected")
    claim_recorder=None
    try:
        from public_telemetry_runtime import LocalClaimRecorder
        claim_recorder=LocalClaimRecorder(a.data_dir)
        telemetry_resources.callback(claim_recorder.close)
    except Exception:
        log("net","local device history unavailable · mining unaffected")
    def speed_report(attempts,elapsed):
        nonlocal peak,last_report,total_hashes
        now=time.monotonic()
        total_hashes+=attempts
        samples.append((now,attempts,elapsed))
        while samples and samples[0][0]<now-900:samples.popleft()
        rate=attempts/max(elapsed,1e-9)
        peak=max(peak,rate)
        if now-last_report<10:return
        def avg(window):
            selected=[x for x in samples if x[0]>=now-window]
            duration=sum(x[2] for x in selected)
            return sum(x[1] for x in selected)/duration if duration else 0
        if telemetry_reporter is not None and now-started>=60:
            try:
                telemetry_reporter.offer(max(0,int(round(avg(60)*1000))))
            except Exception:
                pass # Optional monitoring must never interrupt mining.
        values=" ".join(f"{avg(w):.1f}" if now-started>=w else "-" for w in (10,60,900))
        log("miner",f"speed 10s/60s/15m {paint(values,'1;36')} H/s max {paint(f'{peak:.1f}','36')} H/s · {total_hashes:,} hashes")
        last_report=now
    a.wallet_data_dir.mkdir(parents=True,exist_ok=True,mode=0o700)
    basket=Basket(a.wallet_data_dir/"online-payments-v2.sqlite3")
    remote_packages=[]
    next_mempool_poll=0
    def payment_transactions(parent):
        nonlocal remote_packages,next_mempool_poll
        now=time.monotonic()
        if not offline and now>=next_mempool_poll:
            next_mempool_poll=now+10
            try:
                remote_packages=peers.packages()
                if listener is not None:listener.import_packages(remote_packages)
            except (OSError,ValueError,TypeError,KeyError):
                # Old relay or transient failure: local mining still works.
                pass
        pending=basket.mining_packages(parent,db.chain,db,GENESIS,a.address)
        if listener is not None:listener.import_packages(pending)
        local_packages=listener.pending_packages() if listener is not None else []
        return validated_packages(
            parent, pending + local_packages + remote_packages, GENESIS, a.address,
            apply_transaction=db.chain.validate_mempool_transaction,
        )

    with wallet_writer(a.data_dir):
        from verified_proof_cache import VerifiedProofCache
        from chainstate_store import runtime_checkpoint
        checkpoint = None
        use_checkpoint = (cloud or independent) if a.secure_resume is None else a.secure_resume
        if use_checkpoint:
            try:
                checkpoint = runtime_checkpoint(a.data_dir/"chainstate",a.native,True)
            except (OSError, ValueError):
                if a.secure_resume is True:
                    raise
                # An unusable automatic cache must not prevent a full local replay.
        with ExitStack() as stack:
            from history_audit import BackgroundAudit
            if (a.data_dir/"historical-audit"/"mismatch").exists():
                raise SystemExit("Mining paused: unresolved historical audit mismatch")
            if a.background_verify or checkpoint is not None:
                if checkpoint is None:
                    raise SystemExit("Background verification requires secure resume")
                audit=BackgroundAudit(a.data_dir,a.native,checkpoint,lambda msg:log("bg",msg))
                stack.callback(audit.close)
            cache=VerifiedProofCache(a.data_dir/"verified-proof-cache",a.native) if a.verified_proof_cache else None
            verify=stack.enter_context(Verifier(a.native,cache))
            log("net","loading local journal")
            last_replay_report=time.monotonic()
            with ResearchJournal(a.data_dir/"v2.sqlite3",GENESIS,GENESIS_TIME,INITIAL_TARGET,verify,pow_limit=POW_LIMIT,disk_index=True,checkpoint=checkpoint,checkpoint_interval=60 if checkpoint is not None else 0,replay_progress=report_replay,release_resume=cloud) as db, ExitStack() as services:
                if db.release_sequence:
                    log("net","verified local release prefix sequence %d"%db.release_sequence)
                elif db.restored_sequence or a.secure_resume:
                    log("net","authenticated checkpoint sequence %d"%db.restored_sequence)
                local_height=db.chain.entries[db.chain.tip].height
                log("net",f"local journal ready · height {local_height} · checking network")
                if a.serve_peer is not None:
                    from peer_service import PeerService
                    listener=services.enter_context(PeerService(("127.0.0.1",a.serve_peer),db,GENESIS))
                    listener.timeout=0
                    print("[net] integrated peer listener on 127.0.0.1:%d"%a.serve_peer,flush=True)
                if a.resume_offline:
                    # Journal construction validates local history or authenticates a local checkpoint.
                    # No remote balance, marker file or claimed height is trusted.
                    if db.chain.tip==GENESIS:
                        raise SystemExit("--resume-offline requires nonempty independently validated history")
                    synchronized_once=True
                    offline=True
                    log("net","validated local history restored · peer reconciliation pending")
                if cloud and db.chain.tip!=GENESIS:
                    synchronized_once=True
                sync_network(db)
                log("net",f"{'local provisional' if offline else 'synchronized'} · height {db.chain.entries[db.chain.tip].height}")
                def show_annual(entry):
                    elapsed=db.chain.emission_elapsed(entry)
                    if elapsed>=HORIZON_SECONDS:return
                    progress=annual_progress(CAP,elapsed,entry.state.issued if entry.state else 0,entry.height)
                    average=progress["average_atoms_per_remaining_target_block"]
                    log("miner",f"tahun {progress['year']}/99 · kuota tersisa {_format_msv(progress['remaining_to_year_end_atoms'])} MSV · target blok tersisa {progress['target_blocks_to_year_end']:,} · rata-rata anggaran/blok "+(_format_msv(average)+" MSV" if average is not None else "target terlampaui"))
                show_annual(db.chain.entries[db.chain.tip])
                with MiningScheduler(a.native,fast=not a.light,secure_jit=not a.light,threads=a.threads) as miner:
                    while True:
                        sync_network(db)
                        if audit:audit.schedule(db)
                        parent=db.chain.entries[db.chain.tip]
                        now=int(time.time())
                        if now<=parent.timestamp:time.sleep(1);continue
                        target,key=db.chain.context(parent.block_id)
                        transactions=payment_transactions(parent)
                        payload=encode_payload(a.address,0,transactions)
                        header=ResearchHeader(parent.block_id,sha256(payload).digest(),target,now,0)
                        if miner.key!=key:
                            log("cpu","initializing RandomX mining session")
                        try:
                            miner.set_job(header,key)
                        except RECOVERABLE_NATIVE_ERRORS as exc:
                            retry_mining(exc)
                            continue
                        log("net",paint("new job","35")+f" · height {parent.height+1} · diff {(1<<256)//(target+1):,} · {parent.block_id.hex()[:12]}")
                        while True:
                            if audit:audit.check()
                            slice_start=time.monotonic()
                            slice_nonce=miner.next_nonce
                            try:
                                result=miner.run_slice(8 if audit else (32 if listener is not None else 256))
                            except RECOVERABLE_NATIVE_ERRORS as exc:
                                # Keep completed batches. The interrupted batch returned no usable digests.
                                if miner.next_nonce>slice_nonce:
                                    speed_report(miner.next_nonce-slice_nonce,time.monotonic()-slice_start)
                                retry_mining(exc)
                                break
                            if audit:audit.check()
                            mining_retry_delay=2
                            speed_report(result.attempts,time.monotonic()-slice_start)
                            if result.header is not None:
                                raw=result.header.encode()
                                e=db.accept(raw,payload,local_time=int(time.time()),enqueue=True)
                                publish_network(db)
                                if claim_recorder is not None:
                                    try:
                                        claim_recorder.record(e.block_id.hex(),a.address)
                                    except Exception:
                                        log("net","local device claim unavailable · mining unaffected")
                                coin=e.state.coins.get(e.block_id.hex()+":reward")
                                tier,_,paid=db.chain.settled_reward(parent,e.block_id)
                                # Reward settles the previous miner; report only this wallet's payout.
                                own=coin.atoms if coin is not None and coin.owner==a.address else 0
                                colors={"Empty":"90","Dust":"90","Small":"34","Large":"33","Unique Nugget":"1;35","-":"90"}
                                label=paint(f"{tier:<13} {_format_msv(paid):>12}",colors[tier])
                                balance=balance_for(a.address,e).spendable_next_block
                                other=" (reward miner lain)" if paid and not own else ""
                                log("cpu",paint("accepted","1;32")+f" block {e.height} · {e.block_id.hex()[:12]} · {label} MSV · saldo {paint(_format_msv(balance),'1;36')} MSV{other}")
                                if e.height%60==0:show_annual(e)
                                break
                            if result.next_nonce>=1<<64:raise RuntimeError("nonce exhausted")
                            old=db.chain.tip
                            sync_network(db)
                            if int(time.time())-header.timestamp>=60:break
                            if db.chain.tip==old and transactions!=payment_transactions(db.chain.entries[db.chain.tip]):
                                log("net","payment basket changed · refreshing job")
                                break
                            if db.chain.tip!=old:
                                log("net",f"new block · height {db.chain.entries[db.chain.tip].height}")
                                break
if __name__=="__main__":
    try:main()
    except KeyboardInterrupt:print("\nMAXSAVE dihentikan.",flush=True)

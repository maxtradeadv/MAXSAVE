"""Single entry point for internet-connected Discovery wallet and miner."""
import argparse
import json
from pathlib import Path
import subprocess
import sys
import urllib.request
from contextlib import contextmanager
from .network import default_data_dir, DISCOVERY_GENESIS_ID

URL="https://coin.maxsave.workers.dev/api/status"
WS="wss://coin.maxsave.workers.dev/v1/discovery"

def check_cloud():
    request=urllib.request.Request(URL,headers={"User-Agent":"MAXSAVE-Node/1.0","Accept":"application/json"})
    with urllib.request.urlopen(request,timeout=10) as response:
        status=json.loads(response.read(16384))
    if not status.get("database_ok") or status.get("genesis")!=DISCOVERY_GENESIS_ID.hex():
        raise RuntimeError("Cloud MAXSAVE belum siap atau identitas jaringan berbeda.")
    if not status.get("relay_enabled"):
        raise RuntimeError("Cloud MAXSAVE belum mengaktifkan relay publik.")
    if status.get("token_required") is not False:
        raise RuntimeError("Cloud MAXSAVE belum menggunakan akses publik tanpa token.")
    return status

@contextmanager
def relay(directory):
    child=subprocess.Popen([sys.executable,"-m","maxsave.global_relay","--url",WS,
                           "--data-dir",str(directory)])
    try:
        yield child
    finally:
        if child.poll() is None:
            child.terminate()
            try:
                child.wait(timeout=5)
            except subprocess.TimeoutExpired:
                child.kill()
                child.wait()

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--data-dir",type=Path,default=default_data_dir("discovery"))
    p.add_argument("--port",type=int,default=0)
    p.add_argument("--mine",metavar="ADDRESS")
    p.add_argument("--checkpoint-policy",type=Path,help="Opt into isolated quorum mining using a locally trusted policy")
    p.add_argument("--background-verify",action="store_true",help="Audit the active history in a separate throttled RandomX light session")
    p.add_argument("--light",action="store_true",help="Mine with the smaller RandomX cache instead of the full dataset")
    p.add_argument("--threads",type=int,choices=range(1,5),help="Number of RandomX mining threads (default: 2)")
    p.add_argument("--open", action="store_true", help="Buka wallet di tab browser baru (default untuk wallet).")
    p.add_argument("--peer",action="append",default=[])
    p.add_argument("--peer-seeds",type=Path)
    p.add_argument("--no-cloudflare",action="store_true")
    p.add_argument("--resume-offline",action="store_true",help="Resume independently replayed miner history in peer-only mode")
    p.add_argument("--serve-peer",type=int,help="Integrated miner loopback peer port")
    p.add_argument("--miner-data-dir",type=Path,help="Explicit miner journal directory")
    p.add_argument("--cloud-gateway",action="store_true",help="Explicitly include legacy Cloudflare gateway with configured peers")
    resume = p.add_mutually_exclusive_group()
    resume.add_argument("--secure-resume",dest="secure_resume",action="store_true",default=None,help="Require the authenticated local checkpoint cache")
    resume.add_argument("--no-secure-resume",dest="secure_resume",action="store_false",help="Replay local history without the authenticated checkpoint cache")
    p.add_argument("--prepare-pq-wallet", choices=("create", "open"),
                   help="Siapkan dan periksa wallet ML-DSA-65 lokal sebelum alamatnya aktif di jaringan.")
    p.add_argument("--pq-wallet", action="store_true", help="Buka profil wallet ML-DSA-65.")
    a=p.parse_args(argv)
    if a.pq_wallet and (a.mine or a.prepare_pq_wallet):
        p.error("--pq-wallet hanya untuk sesi Wallet Online")
    if a.prepare_pq_wallet and (a.mine or a.open or a.peer or a.peer_seeds or a.cloud_gateway or a.no_cloudflare):
        p.error("--prepare-pq-wallet harus dijalankan sendiri dengan --data-dir opsional")
    if a.cloud_gateway and a.no_cloudflare:p.error("conflicting gateway options")
    if (a.checkpoint_policy or a.background_verify or a.light or a.threads is not None or a.resume_offline or a.serve_peer is not None or a.miner_data_dir is not None) and not a.mine:p.error("miner options require --mine")
    if (a.resume_offline or a.serve_peer is not None) and not a.no_cloudflare:p.error("offline resume and integrated peer service require --no-cloudflare")
    try:
        if a.prepare_pq_wallet:
            from .pq_wallet import prepare_wallet
            print(json.dumps(prepare_wallet(a.data_dir, a.prepare_pq_wallet), sort_keys=True))
            return 0
        if a.pq_wallet:
            from .hashed_spend import ensure_ml_dsa_backend
            ensure_ml_dsa_backend()
        from .online_wallet import serve, native_path, ensure_native, node
        from peer_discovery import bootstrap_peers
        urls=bootstrap_peers(a.peer,a.peer_seeds,data_dir=a.data_dir,cloud_gateway=node.URL,include_gateway=a.cloud_gateway)
        if a.no_cloudflare and not urls and not a.checkpoint_policy:p.error("--no-cloudflare requires configured peers")
        if a.mine:
            ensure_native()
            flags=[flag for url in urls for flag in ("--peer",url)]
            if a.checkpoint_policy:flags.extend(["--checkpoint-policy",str(a.checkpoint_policy)])
            if a.background_verify:flags.append("--background-verify")
            if a.light:flags.append("--light")
            if a.threads is not None:flags.extend(["--threads",str(a.threads)])
            if a.no_cloudflare:flags.append("--no-cloudflare")
            if a.secure_resume is True:flags.append("--secure-resume")
            if a.secure_resume is False:flags.append("--no-secure-resume")
            if a.resume_offline:flags.append("--resume-offline")
            if a.serve_peer is not None:flags.extend(["--serve-peer",str(a.serve_peer)])
            if a.miner_data_dir is not None:flags.extend(["--data-dir",str(a.miner_data_dir)])
            if getattr(sys, "frozen", False):
                sys.argv[1:]=["--native",str(native_path()),"--address",a.mine,"--wallet-data-dir",str(a.data_dir)]+flags
                return node.main()
            return subprocess.call([sys.executable,str(native_path().parent/"engine-v2"/"online_node.py"),"--native",str(native_path()),"--address",a.mine,"--wallet-data-dir",str(a.data_dir)]+flags)
        peers=urls
        if a.pq_wallet:
            serve(a.data_dir,a.port,peer_urls=peers,secure_resume=bool(a.secure_resume),pq_wallet=True)
        elif a.secure_resume:serve(a.data_dir,a.port,peer_urls=peers,secure_resume=True)
        elif peers:serve(a.data_dir,a.port,peer_urls=peers)
        else:serve(a.data_dir,a.port)
        return 0
    except KeyboardInterrupt:
        return 130
    except Exception as exc:
        print("MAXSAVE online gagal: "+str(exc),file=sys.stderr)
        return 1
if __name__=="__main__":
    sys.exit(main())

"""Single entry point for internet-connected Discovery wallet and miner."""
import argparse
import getpass
import json
import os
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
        raise RuntimeError("Cloud MAXSAVE belum memiliki secret PILOT_TOKEN.")
    return status

def token_for(directory):
    path=directory/"cloud-token"
    token=os.environ.get("MAXSAVE_RELAY_TOKEN") or (path.read_text().strip() if path.is_file() else "")
    if not token:
        token=getpass.getpass("Token koneksi MAXSAVE (sekali saja): ").strip()
    if len(token)<32 or "\r" in token or "\n" in token:
        raise ValueError("Token koneksi tidak valid.")
    return token

@contextmanager
def relay(directory,token):
    env=dict(os.environ,MAXSAVE_RELAY_TOKEN=token)
    child=subprocess.Popen([sys.executable,"-m","maxsave.global_relay","--url",WS,
                           "--data-dir",str(directory)],env=env)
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

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--data-dir",type=Path,default=default_data_dir("discovery"))
    p.add_argument("--port",type=int,default=0)
    p.add_argument("--remember-token",action="store_true")
    p.add_argument("--mine",metavar="ADDRESS")
    a=p.parse_args()
    try:
        import websocket
        check_cloud()
        a.data_dir.mkdir(parents=True,exist_ok=True,mode=0o700)
        token=token_for(a.data_dir)
        # Verify admission before opening the local wallet. Never silently fall back.
        ws=websocket.create_connection(WS,timeout=8,header=["Authorization: Bearer "+token,"User-Agent: MAXSAVE-Node/1.0"],redirect_limit=0)
        ws.close()
        if a.remember_token:
            path=a.data_dir/"cloud-token"
            if not path.exists():
                fd=os.open(str(path),os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
                with os.fdopen(fd,"w") as f:
                    f.write(token+"\n")
        print("MAXSAVE internet: "+WS,flush=True)
        with relay(a.data_dir,token):
            if a.mine:
                cmd=[sys.executable,"-m","maxsave.local","--network","discovery","--data-dir",str(a.data_dir),"mine-cpu",a.mine]
            else:
                cmd=[sys.executable,"-m","maxsave.wallet_ui","--network","discovery","--data-dir",str(a.data_dir),"--port",str(a.port),"--open-browser"]
            return subprocess.call(cmd)
    except KeyboardInterrupt:
        return 130
    except Exception as exc:
        print("MAXSAVE online gagal: "+str(exc),file=sys.stderr)
        return 1
if __name__=="__main__":
    sys.exit(main())

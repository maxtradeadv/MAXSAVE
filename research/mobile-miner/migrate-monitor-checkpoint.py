"""Offline checkpoint migration for explicitly audited source revisions.

Run only with the relay stopped. No network, proof bypass, or journal rewriting.
Unknown source changes and unauthenticated checkpoints are rejected.
"""
import argparse
import hmac
import sqlite3
import subprocess
import sys
from pathlib import Path

ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/"engine-v2"))
sys.path.insert(0,str(ROOT))
from branch_checkpoint import BranchCheckpoint
from chainstate_store import rules_fingerprint,local_secret
from chainstate_snapshot import decode_snapshot,_tag,_context
from maxsave.local import wallet_writer

OLD="0023ce0"
TARGET="03445a044bad3d67aabd7bffcc3f11966584be4e"
COMMUNITY_BASE="e620881669fa750f08f6a97bb6c58e79c388cfc9"
COMMUNITY_MAIN="2c2f053d52cba5f2e1692578f2e1adde19416195"
COMMUNITY_TARGET="2c108528b939e2809408865a2327e93527be974d"
GENESIS=bytes.fromhex("c481fc8b33c7afc45acb8c5d740a81789a69b7895309283aa5145328eef5d389")

def git(root,*args):
    return subprocess.check_output(["git","-C",str(root),*args])

def relevant(name):
    return (name.startswith(("engine-v2/","maxsave/")) and name.endswith(".py")
            or name=="maxsave/online-wallet-upgrade.mjs")

def check_source(root,ref,*,target=False):
    names={n for n in git(root,"ls-tree","-r","--name-only",ref).decode().splitlines() if relevant(n)}
    actual={p.relative_to(root).as_posix() for folder in ("engine-v2","maxsave")
            for p in (root/folder).rglob("*.py")}
    actual.add("maxsave/online-wallet-upgrade.mjs")
    if actual!=names:raise ValueError("unexpected source files")
    for name in sorted(names):
        p=root/name
        if p.is_symlink():raise ValueError("symlink source")
        expected=git(root,"show",ref+":"+name)
        if target and name=="engine-v2/chainstate_store.py":
            expected=expected.replace("def rules_fingerprint(executable):\n    root=Path(__file__).resolve().parents[1]\n    digest=hashlib.sha256(b\"MSV-local-state-rules-v1\\x00\")\n    for folder in (\"engine-v2\",\"maxsave\"):\n        for path in sorted((root/folder).rglob(\"*.py\")):\n            name=path.relative_to(root).as_posix().encode(\"utf8\")\n            digest.update(len(name).to_bytes(4,\"big\")+name)\n            digest.update(hashlib.sha256(path.read_bytes()).digest())\n    upgrade_config = root / \"maxsave\" / \"online-wallet-upgrade.mjs\"\n    digest.update(hashlib.sha256(upgrade_config.read_bytes()).digest())\n    native=hashlib.sha256()\n    with Path(executable).open(\"rb\") as handle:\n        for chunk in iter(lambda:handle.read(65536),b\"\"):native.update(chunk)\n    digest.update(native.digest())\n    return digest.digest()\n".encode(),
                "def rules_fingerprint(executable, *, root=None, legacy=False):\n    root=Path(__file__).resolve().parents[1] if root is None else Path(root)\n    digest=hashlib.sha256(b\"MSV-local-state-rules-v1\\x00\" if legacy else b\"MSV-local-state-rules-v2\\x00\")\n    for folder in (\"engine-v2\",\"maxsave\"):\n        for path in sorted((root/folder).rglob(\"*.py\")):\n            relative=path.relative_to(root).as_posix()\n            # Exclude only the isolated display index and its test. Mixed\n            # validator/transport modules remain conservatively bound.\n            if not legacy and relative in (\"engine-v2/monitor_index.py\", \"engine-v2/test_monitor_index.py\"):\n                continue\n            name=relative.encode(\"utf8\")\n            digest.update(len(name).to_bytes(4,\"big\")+name)\n            digest.update(hashlib.sha256(path.read_bytes()).digest())\n    upgrade_config = root / \"maxsave\" / \"online-wallet-upgrade.mjs\"\n    digest.update(hashlib.sha256(upgrade_config.read_bytes()).digest())\n    native=hashlib.sha256()\n    with Path(executable).open(\"rb\") as handle:\n        for chunk in iter(lambda:handle.read(65536),b\"\"):native.update(chunk)\n    digest.update(native.digest())\n    return digest.digest()\n".encode())
        if p.read_bytes()!=expected:raise ValueError("unaudited source change: "+name)

def migrate(db,secret,old_rules,new_rules,*,apply=False):
    cp=BranchCheckpoint.__new__(BranchCheckpoint)
    cp.db=db;cp.secret=secret;cp.rules=old_rules
    row=db.execute("SELECT seq,count,tip,raw,mac,tag FROM branch_checkpoint WHERE id=1").fetchone()
    if row is None:raise ValueError("checkpoint missing")
    seq,count,tip,raw,mac,tag=row
    if not hmac.compare_digest(tag,cp.digest(seq,count,tip,raw,mac)):
        raise ValueError("legacy checkpoint authentication failed")
    height=db.execute("SELECT height FROM saved_verified_entries WHERE id=?",(tip,)).fetchone()[0]
    decode_snapshot(raw,mac,genesis=GENESIS,tip=tip,rules=old_rules,secret=secret,height=height)
    new_mac=_tag(secret,_context(GENESIS,tip,new_rules),raw)
    cp.rules=new_rules
    new_tag=cp.digest(seq,count,tip,raw,new_mac)
    if apply:
        db.execute("UPDATE branch_checkpoint SET mac=?,tag=? WHERE id=1",(new_mac,new_tag))
    return seq

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--old-root",type=Path,required=True)
    p.add_argument("--data-dir",type=Path,required=True)
    p.add_argument("--native",type=Path,required=True)
    p.add_argument("--community-upgrade",action="store_true",help="Authenticate the audited #157 transition from the production monitor revision")
    p.add_argument("--funnel-upgrade",action="store_true",help="Authenticate the transition from #157 to Funnel recovery")
    p.add_argument("--rollback",action="store_true",help="Reverse the authenticated #157 transition")
    p.add_argument("--apply",action="store_true")
    a=p.parse_args()
    if a.rollback and not (a.community_upgrade or a.funnel_upgrade):p.error("select an upgrade to roll back")
    if a.funnel_upgrade:
        if a.community_upgrade:p.error("select only one upgrade")
        check_source(a.old_root,"5dc7bd067e997d6dc91351dc6032eb83d8ef3458")
        check_source(ROOT,"60c4b6d2da602ab73caa7be793d8475e6da1331b")
    elif a.community_upgrade:
        try:
            check_source(a.old_root,COMMUNITY_MAIN)
        except ValueError:
            check_source(a.old_root,COMMUNITY_BASE)
    else:
        check_source(a.old_root,OLD)
    if not a.funnel_upgrade:
        check_source(ROOT,COMMUNITY_TARGET if a.community_upgrade else TARGET,target=not a.community_upgrade)
    old=rules_fingerprint(a.native,root=a.old_root,legacy=not (a.community_upgrade or a.funnel_upgrade))
    new=rules_fingerprint(a.native)
    if a.rollback:
        old,new=new,old
    with wallet_writer(a.data_dir):
        # Do not create a missing key or database.
        if not (a.data_dir/"chainstate/chainstate.key").is_file():raise ValueError("key missing")
        secret=local_secret(a.data_dir/"chainstate")
        path=(a.data_dir/"v2.sqlite3").resolve()
        db=sqlite3.connect(path.as_uri()+("?mode=rw" if a.apply else "?mode=ro"),uri=True)
        try:
            with db:
                if a.apply:db.execute("BEGIN IMMEDIATE")
                seq=migrate(db,secret,old,new,apply=a.apply)
            print("Checkpoint authentication PASS; sequence",seq,"; migrated" if a.apply else "; dry-run only")
        finally:db.close()

if __name__=="__main__":main()

"""Offline package signing and verification. Run from an independently trusted checkout."""
import argparse
import getpass
import hashlib
from pathlib import Path
import re
import zipfile
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding

PIN = "4796d5e8335f0b4216ce6f3d956ae734ac44731c67cf7e3b85dc36e4a4bd7731"
KEY = Path(__file__).resolve().parents[1]/"maxsave/native-release/MAXSAVE-RELEASE-PUBLIC.pem"
TARGETS = {
    "linux-x64": {"MAXSAVE"},
    "windows-x64": {"MAXSAVE.exe"},
    "macos-x64": {"MAXSAVE.app/Contents/MacOS/MAXSAVE", "MAXSAVE.app/Contents/Info.plist"},
}


def public_key():
    key = serialization.load_pem_public_key(KEY.read_bytes())
    der = key.public_bytes(serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)
    if hashlib.sha256(der).hexdigest() != PIN:
        raise ValueError("Wrong release key")
    return key


def manifest(folder, commit, targets):
    if not re.fullmatch("[0-9a-f]{40}", commit):
        raise ValueError("Expected the full trusted release commit")
    rows = ["# MAXSAVE Desktop v1 " + commit]
    for target in targets:
        path = folder / f"MAXSAVE-{target}.zip"
        if path.is_symlink() or not path.is_file() or path.stat().st_size > 150_000_000:
            raise ValueError(path)
        with zipfile.ZipFile(path) as z:
            if sorted(z.namelist()) != sorted(TARGETS[target]) or any(
                i.file_size > 200_000_000 or ((i.external_attr >> 16) & 0o170000) not in (0, 0o100000)
                for i in z.infolist()
            ):
                raise ValueError("Unexpected desktop ZIP layout")
        rows.append(hashlib.sha256(path.read_bytes()).hexdigest() + "  " + path.name)
    return ("\n".join(rows)+"\n").encode("ascii")


def verify(folder, commit, target=None):
    data = (folder/"SHA256SUMS").read_bytes()
    public_key().verify((folder/"SHA256SUMS.sig").read_bytes(),data,padding.PKCS1v15(),hashes.SHA256())
    if target:
        header, row = manifest(folder,commit,[target]).splitlines()
        lines = data.splitlines()
        if lines[0] != header or lines.count(row) != 1:
            raise ValueError("Desktop package does not match the signed release")
    elif data != manifest(folder,commit,TARGETS):
        raise ValueError("Desktop release mismatch")


def sign(folder, commit, key_path):
    data = manifest(folder,commit,TARGETS)
    print(data.decode(), flush=True)
    if input("Check all three hashes against the CI summaries. Type SIGN to continue: ") != "SIGN":
        raise SystemExit("Cancelled")
    key = serialization.load_pem_private_key(key_path.read_bytes(),getpass.getpass("Release password: ").encode())
    sig = key.sign(data,padding.PKCS1v15(),hashes.SHA256())
    public_key().verify(sig,data,padding.PKCS1v15(),hashes.SHA256())
    for name, payload in (("SHA256SUMS",data),("SHA256SUMS.sig",sig)):
        with (folder/name).open("xb") as output:
            output.write(payload)
    verify(folder,commit)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("action", choices=["sign","verify"])
    p.add_argument("folder", type=Path)
    p.add_argument("commit")
    p.add_argument("--target", choices=TARGETS)
    args = p.parse_args()
    if args.action == "sign":
        sign(args.folder,args.commit,Path.home()/"MAXSAVE-release-keys/release-private.pem")
    else:
        verify(args.folder,args.commit,args.target)
    print("MAXSAVE Desktop verified")

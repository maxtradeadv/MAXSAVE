"""Build on the target x64 OS. Only use an authenticated native release."""
import sys
import platform
import subprocess
import tempfile
import zipfile
import plistlib
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from maxsave.native_release import PLATFORMS, signed_digest, matches_archive


def build(downloads, output):
    variant = PLATFORMS[platform.system()]
    name = f"maxsave-engine-{variant}.zip"
    data = (downloads / name).read_bytes()
    if not matches_archive(data, signed_digest(name)):
        raise SystemExit("Engine digest mismatch")
    output.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=ROOT) as tmp:
        tmp = Path(tmp)
        engine = tmp / name.replace(".zip", ".verified.zip")
        engine.write_bytes(data)
        cmd = [sys.executable, "-m", "PyInstaller", "--onefile", "--console",
               "--noupx", "--name", "MAXSAVE", "--paths", "engine-v2",
               "--paths", "research/mobile-miner", "--paths", str(ROOT),
               "--distpath", str(tmp/"dist"), "--workpath", str(tmp/"build"),
               "--specpath", str(tmp)]
        for path, target in [(engine, "."), ("maxsave/wallet_web","maxsave/wallet_web"),
                             ("maxsave/native-release","maxsave/native-release"),
                             ("maxsave/online-wallet-upgrade.mjs","maxsave"),
                             ("maxsave/mining-checkpoint-v1.json","maxsave"),
                             ("pwa/coin.png","pwa")]:
            cmd += ["--add-data", f"{ROOT/path}:{target}"]
        for module in ("public-telemetry","public-telemetry-history","public-telemetry-https"):
            cmd += ["--add-data", f"{ROOT}/research/mobile-miner/{module}.py:."]
        subprocess.run(cmd+[str(ROOT/"desktop/entry.py")], cwd=ROOT, check=True)
        exe = tmp/"dist"/("MAXSAVE.exe" if sys.platform=="win32" else "MAXSAVE")
        for args in (["--self-test"], ["--help"], ["relay","--help"]):
            subprocess.run([str(exe),*args], cwd=tmp, check=True, timeout=90)
        if sys.platform=="darwin":
            mac = exe.parent/"MAXSAVE.app/Contents/MacOS"
            mac.mkdir(parents=True)
            shutil.move(exe, mac/"MAXSAVE")
            (mac.parent/"Info.plist").write_bytes(plistlib.dumps(dict(
                CFBundleExecutable="MAXSAVE",CFBundleName="MAXSAVE",CFBundlePackageType="APPL",
                CFBundleIdentifier="org.maxsave.desktop",CFBundleVersion="1")))
        with zipfile.ZipFile(output/f"MAXSAVE-{variant}.zip","w",zipfile.ZIP_DEFLATED) as archive:
            for path in sorted((tmp/"dist").rglob("*")):
                if path.is_file():
                    archive.write(path,path.relative_to(tmp/"dist"))


if __name__ == "__main__":
    build(*map(Path,sys.argv[1:]))

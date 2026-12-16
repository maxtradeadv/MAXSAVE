"""Optional macOS helper. Run as logged-in admin, never as root."""
import argparse
import os
from pathlib import Path
import plistlib
import subprocess
import sys
import tempfile
import time

LABEL = 'org.maxsave.relaymsv-backfill'
DIR = Path('/Library/LaunchDaemons')
PLIST = DIR/(LABEL+'.plist')
DISABLED = DIR/(LABEL+'.disabled')
PEER = DIR/'org.maxsave.relaymsv-peer.plist'
USER = 'relaymsv'
PY = '/Library/Frameworks/Python.framework/Versions/3.12/bin/python3.12'
CTL = '/bin/launchctl'


def require(ok, message):
    if not ok:
        raise SystemExit(message)


def root(*args, **kw):
    return subprocess.run(['/usr/bin/sudo','-n',*map(str,args)],cwd='/',timeout=30,**kw)


def loaded():
    return root(CTL,'print','system/'+LABEL,stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL).returncode == 0


def locations(peer, home):
    require(peer['UserName']==USER, 'Unexpected peer account')
    args=peer['ProgramArguments']
    folder=Path(args[args.index('--data-dir')+1])
    require(folder.parent.parent==home and folder.parent.name.startswith('.msv-service-')
            and folder.name=='relay' and '..' not in folder.parts, 'Unexpected journal location')
    require(args[args.index('--port')+1]=='18444' and '--discover-peers' in args, 'Check relay port/discovery')
    return folder/'v2.sqlite3'


def arguments(source,journal):
    compile(source,'relay_backfill.py','exec')
    return [PY,'-I','-B','-u','-c',source,'--port','18444','--journal',str(journal)]


def config(args):
    # Embedded script avoids executing any path under the administrator's home.
    return dict(Label=LABEL,UserName=USER,ProgramArguments=args+['--report','--watch','--publish'],
                KeepAlive=True,RunAtLoad=True,ThrottleInterval=120,Umask=63,
                WorkingDirectory='/',ProcessType='Background',Nice=10)


def disable():
    if PLIST.exists():
        root('/bin/mv',PLIST,DISABLED,check=True)
    if loaded():
        root(CTL,'bootout','system/'+LABEL)
        for _ in range(20):
            if not loaded():
                break
            time.sleep(1)
    require(not loaded() and not PLIST.exists(),'Check launchctl status')
    print('Backfill OFF. Peer and bridge unchanged.')


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('action', choices=['check','install','disable','status'])
    action=p.parse_args().action
    require(sys.platform=='darwin' and os.getuid()!=0, 'Run as iMac login user')
    import pwd
    subprocess.run(['/usr/bin/sudo','-v'],check=True)
    if action=='disable':
        disable()
        return
    if action=='status':
        out=root(CTL,'print','system/'+LABEL,capture_output=True,text=True)
        if out.returncode:
            sys.exit('Backfill not loaded')
        for line in out.stdout.splitlines():
            if line.strip().startswith(('state =','pid =','runs =','last exit code =')):
                print(line.strip())
        job=plistlib.loads(PLIST.read_bytes())['ProgramArguments']
        directory=Path(job[job.index('--journal')+1]).parent
        # Never display a file with administrator privileges.
        result=root('-H','-u',USER,'/usr/bin/head','-c','512',directory/'backfill-status.json',
                    capture_output=True,text=True)
        if result.returncode==0:
            import json
            print(json.dumps(json.loads(result.stdout)))
        return
    account=pwd.getpwnam(USER)
    require(account.pw_uid==503 and 80 not in os.getgrouplist(USER,account.pw_gid),'Check account')
    journal=locations(plistlib.loads(PEER.read_bytes()),Path(account.pw_dir))
    source=Path(__file__).with_name('relay_backfill.py').read_text(encoding='utf-8')
    args=arguments(source,journal)
    # Preview as service user. No privileged interpreter runs downloaded code.
    result=subprocess.run(['/usr/bin/sudo','-n','-H','-u',USER,*args],
                          cwd='/',timeout=130,text=True,stdout=subprocess.PIPE)
    print(result.stdout.strip())
    require(result.returncode==0,'STOP · preview failed')
    if action=='check':
        return
    require('tip present' in result.stdout or 'preview ' in result.stdout,'Check cache before install')
    require(not loaded() and not os.path.lexists(PLIST),'Already installed. Use status.')
    with tempfile.TemporaryDirectory(dir='/private/tmp') as tmp:
        src=Path(tmp)/'service.plist'
        src.write_bytes(plistlib.dumps(config(args)))
        subprocess.run(['/usr/bin/plutil','-lint',str(src)],check=True)
        root('/usr/bin/install','-o','root','-g','wheel','-m','644',src,PLIST,check=True)
    try:
        root(CTL,'bootstrap','system',PLIST,check=True)
        time.sleep(3)
        require(loaded(),'Activation failed')
    except BaseException:
        disable()
        raise
    print('Backfill loaded as relaymsv. Verify status and cache separately.')


if __name__=='__main__':
    try:
        main()
    except subprocess.SubprocessError as exc:
        sys.exit('STOP · '+type(exc).__name__)

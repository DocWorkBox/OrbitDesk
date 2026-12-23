"""Local, opt-in expression hooks. No configuration editor, shell or user hook trust."""
import hashlib
import json
import os
from pathlib import Path,PureWindowsPath
import re
import subprocess
import tempfile

from OrbitDesk import WORK_STATES

NAME='orbit-signals'
MARKET='orbitdesk-local'
SERVER='orbit_signals'
ID=NAME+'@'+MARKET
VERSION='0.1.0'  # Catalog compatibility version. Independent of the desktop release.
# Audited signed Win64 npm build of OpenAI Codex CLI 0.159.2.
# Other builds can use the generated marketplace with the CLI of their choosing.
CLI_SIZE=324702000
CLI_SHA='52f75c649bebb8001102a1dd129c1ea6d02b0940321e6d7e82ee0526753bd58a'


class Failure(Exception):pass


def safe(path):
    candidate=PureWindowsPath(path)
    if (not candidate.is_absolute() or not re.fullmatch('[A-Za-z]:',candidate.drive)
            or '..' in candidate.parts or any(not t or t!=t.rstrip(' .') for t in candidate.parts[1:])
            or re.search(r'[\x00-\x1f\x7f<>:"|?*$\u2018-\u201F\u2028\u2029\u202a-\u202e\u2066-\u2069]',str(candidate)[2:])):
        raise Failure('PLUGIN_PATH')
    return candidate


def normal_dir(path):
    safe(path)
    for part in (path,*path.parents):
        if part.is_symlink() or part.is_junction() or (part.exists() and not part.is_dir()):
            raise Failure('PLUGIN_PATH')


def location(root):
    normal_dir(root)
    return root/'CodexBridge'/('catalog-'+VERSION)


def package(worker):
    exe=safe(worker)
    if exe.name!='OrbitWorker.exe' or exe.parent.name!='engine':raise Failure('PLUGIN_PATH')
    command={'command':str(exe),'args':['--mcp']}
    hooks={key:[{'hooks':[dict(type='mcp_tool',server=SERVER,tool='orbit_hook',
              timeout=2,input={'event':key})]}] for key in WORK_STATES}
    folder='plugins/'+NAME+'/'
    # CLI 0.159.2 detects this compatibility manifest and .mcp.json together.
    docs={
        '.agents/plugins/marketplace.json':dict(name=MARKET,plugins=[dict(name=NAME,
            source=dict(source='local',path='./plugins/'+NAME),category='Productivity',
            policy=dict(installation='AVAILABLE',authentication='ON_INSTALL'))]),
        folder+'.codex-plugin/plugin.json':dict(name=NAME,version=VERSION,
            description='在星眸桌搭上显示本机 Codex 的工作状态。',
            hooks='./hooks/hooks.json',mcpServers='./.mcp.json',
            interface=dict(displayName='星眸工作表情',category='Productivity',
                developerName='Orbit Desk',shortDescription='把本机 Codex 的六类事件映射为手环表情。')),
        folder+'.mcp.json':{'mcpServers':{SERVER:command}},
        folder+'hooks/hooks.json':dict(hooks=hooks),
    }
    return {k:(json.dumps(v,ensure_ascii=False,indent=2)+'\n').encode('utf8') for k,v in docs.items()}


def verified(base,files):
    normal_dir(base)
    if not base.is_dir():raise Failure('PLUGIN_FILES')
    expected=set(files)
    directories={p.as_posix() for k in files for p in Path(k).parents if p!=Path('.')}
    def invalid(_=None):raise Failure('PLUGIN_FILES')
    for root,dirs,names in os.walk(base,onerror=invalid,followlinks=False):
        for item in dirs+names:
            cur=Path(root)/item
            rel=cur.relative_to(base).as_posix()
            if cur.is_symlink() or cur.is_junction():invalid()
            if item in dirs:
                if rel not in directories:invalid()
                directories.remove(rel)
                continue
            if (rel not in expected or not cur.is_file() or cur.stat().st_size!=len(files[rel])
                    or cur.read_bytes()!=files[rel]):invalid()
            expected.remove(rel)
    if expected or directories:invalid()


def export(root,worker):
    files=package(worker)
    dest=location(root)
    normal_dir(dest)
    if not dest.exists():
        dest.parent.mkdir(parents=True,exist_ok=True)
        normal_dir(dest.parent)
        with tempfile.TemporaryDirectory(prefix='stage-',dir=dest.parent) as temp:
            stage=Path(temp)/'plugin'
            for name,body in files.items():
                file=stage/name
                file.parent.mkdir(parents=True,exist_ok=True)
                with file.open('xb') as fd:fd.write(body)
            verified(stage,files)
            stage.rename(dest)  # Windows fails if the destination exists.
    verified(dest,files)
    path=str(dest).replace("'","''")
    manual=f"codex plugin marketplace add '{path}'\nif ($LASTEXITCODE -eq 0) {{ codex plugin add {ID} }}\n"
    return dict(directory=str(dest),manual=manual)


def default_cli():
    parent=Path(os.environ.get('APPDATA',''))
    return (parent/'npm/node_modules/@openai/codex/node_modules/@openai/codex-win32-x64'
            /'vendor/x86_64-pc-windows-msvc/bin/codex.exe')


def supported(cli):
    try:
        if os.name!='nt' or cli!=default_cli():return False
        normal_dir(cli.parent)
        if cli.is_symlink() or not cli.is_file() or cli.stat().st_size!=CLI_SIZE:return False
        with cli.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()==CLI_SHA
    except (Failure,OSError):return False


def commands(cli,root):
    if not supported(cli):raise Failure('PLUGIN_CLI')
    normal_dir(root)
    def call(*args):
        try:
            # No terminal, prompt, auth command or trust override. CLI JSON stays here.
            env={k:v for k,v in os.environ.items() if k.upper() in {
                'SYSTEMROOT','SYSTEMDRIVE','WINDIR','COMSPEC','PATH','PATHEXT','PROCESSOR_ARCHITECTURE',
                'TEMP','TMP','HOME','HOMEDRIVE','HOMEPATH','USERPROFILE','APPDATA','LOCALAPPDATA','CODEX_HOME'}}
            result=subprocess.run([str(cli),'plugin',*args],cwd=root,env=env,stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,timeout=14,creationflags=subprocess.CREATE_NO_WINDOW)
            if result.returncode:raise Failure('PLUGIN_COMMAND')
            if args[-1]!='--json':return {}
            if len(result.stdout)>4_000_000:raise Failure('PLUGIN_COMMAND')
            def unique(pairs):
                data=dict(pairs)
                if len(data)!=len(pairs):raise ValueError()
                return data
            data=json.loads(result.stdout,object_pairs_hook=unique)
            if not isinstance(data,dict):raise Failure('PLUGIN_COMMAND')
            return data
        except (ValueError,OSError,RecursionError,subprocess.SubprocessError):
            raise Failure('PLUGIN_COMMAND') from None
    return call


def match_path(path,wanted):
    if not isinstance(path,str):return False
    return PureWindowsPath(path.removeprefix('\\\\?\\'))==PureWindowsPath(wanted)


def manage(root,worker,mode,cli):
    """Operate only on one local source with matching content and plugin ID."""
    if mode not in ('add','remove'):raise Failure('PLUGIN_COMMAND')
    catalog=location(root)
    files=package(worker)
    verified(catalog,files)
    def validate_records(data,key):
        entries=data.get(key)
        if not isinstance(entries,list) or any(type(row)!=dict for row in entries):
            raise Failure('PLUGIN_COMMAND')
        return entries
    def registered():
        rows=validate_records(cli('marketplace','list','--json'),'marketplaces')
        if any(type(row.get('name'))!=str for row in rows):raise Failure('PLUGIN_COMMAND')
        ours=[r for r in rows if r['name'].casefold()==MARKET]
        if not ours:return False
        if len(ours)!=1 or ours[0]['name']!=MARKET or not match_path(ours[0].get('root'),catalog):
            raise Failure('PLUGIN_CONFLICT')
        return True
    def installed():
        items=validate_records(cli('list','-m',MARKET,'--json'),'installed')
        if not items:return False
        record=items[0]
        src=record.get('source')
        if (len(items)!=1 or record.get('pluginId')!=ID or record.get('version')!=VERSION
                or record.get('installed') is not True or type(src)!=dict
                or src.get('source')!='local' or not match_path(src.get('path'),catalog/'plugins'/NAME)):
            raise Failure('PLUGIN_CONFLICT')
        if mode=='add' and record.get('enabled') is not True:raise Failure('PLUGIN_DISABLED')
        return True
    if not registered():
        if mode=='remove':return dict(installed=False)
        cli('marketplace','add',str(catalog))
        if not registered():raise Failure('PLUGIN_COMMAND')
    present=installed()
    if mode=='add':
        if not present:
            verified(catalog,files)
            cli('add',ID)
            if not installed():raise Failure('PLUGIN_COMMAND')
        return dict(installed=True)
    if present:
        cli('remove',ID)
        if installed():raise Failure('PLUGIN_COMMAND')
    if registered():
        verified(catalog,files)
        cli('marketplace','remove',MARKET)
        if registered():raise Failure('PLUGIN_COMMAND')
    return dict(installed=False)

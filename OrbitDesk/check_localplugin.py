"""Real Windows Codex test, isolated disposable user profile. Never run or trust a hook."""
import argparse
from pathlib import Path
import os
import shutil
import tempfile
from unittest.mock import patch
import json
import subprocess
from OrbitDesk import VERSION,localplugin as p,WORK_STATES
from OrbitDesk.check_events import Stdio


def check_signals(worker,lab,env,home):
    """Drive the packaged stdio tools against a temporary lock, not the user's link."""
    import msvcrt
    assert home.resolve().is_relative_to(lab.resolve())
    fake=home/'direct'
    fake.mkdir()
    assert not (home/'settings.json').exists()
    with (fake/'connection.lock').open('x+b') as fd, Stdio([str(worker),'--mcp'],lab,env) as s:
        msvcrt.locking(fd.fileno(),msvcrt.LK_NBLCK,1)
        s.request('initialize',{'clientInfo':{'name':'events-test','version':VERSION},
                                'protocolVersion':'2025-11-25','capabilities':{}})
        s.request('notifications/initialized',{},True)
        def push(event):
            result=s.request('tools/call',{'name':'orbit_hook','arguments':{'event':event}})
            assert not result['isError'] and result['content']==[{'type':'text','text':'{}'}]
        push('Stop')
        assert not (fake/'work.json').exists()
        (home/'settings.json').write_text(json.dumps(dict(keyword='你好星眸',key='none',
                                              autostart=False,workEvents=True)),'utf8')
        for event,face in WORK_STATES.items():
            push(event)
            packet=json.loads((fake/'work.json').read_bytes())
            assert packet['state']==face and set(packet)=={'state','at'}
        assert not (home/'standby-state').exists()
        assert not (fake/'preview.json').exists()
    print('PACKAGED_MCP_SIGNALS',len(WORK_STATES),'private event names only')


def check(worker,packaged=False):
    exe=p.default_cli()
    if not p.supported(exe):raise SystemExit('CLI_NOT_PINNED')
    build=Path(__file__).resolve().parent/'.build'
    build.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=build,prefix='test-插件 ') as tmp:
        dir=Path(tmp).resolve()
        env={k:os.environ[k] for k in ('SYSTEMROOT','SYSTEMDRIVE','WINDIR','COMSPEC','PATH','PATHEXT','PROCESSOR_ARCHITECTURE') if k in os.environ}
        for key in ('CODEX_HOME','HOME','USERPROFILE','APPDATA','LOCALAPPDATA','TEMP','TMP'):
            dest=dir/key if key not in ('HOME','USERPROFILE') else dir
            dest.mkdir(exist_ok=True)
            env[key]=str(dest)
        home=dir/'LOCALAPPDATA/OrbitDesk'
        home.mkdir()
        def request(action):
            req=dict(action=action,args={} if action=='codexPlugin' else dict(confirmed=True))
            result=subprocess.run([str(worker),'--request'],cwd=dir,env=env,timeout=90,
                input=(json.dumps(req)+'\n').encode('ascii'),stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,creationflags=subprocess.CREATE_NO_WINDOW,check=True)
            output=json.loads(result.stdout)
            assert output.get('ok') is True,output.get('error')
            return output
        if packaged:
            export=request('codexPlugin')
            assert export['direct'] is False
            # Use a private copy of the same pinned CLI. Do not point APPDATA at
            # the real profile when testing the actual packaged command handler.
            with patch.dict(os.environ,env,clear=True):
                sandbox_cli=p.default_cli()
                assert sandbox_cli.resolve().is_relative_to(dir/'APPDATA')
                sandbox_cli.parent.mkdir(parents=True,exist_ok=True)
                shutil.copyfile(exe,sandbox_cli)
                assert p.supported(sandbox_cli)
            export=request('codexPlugin')
            assert export['direct'] is True
        else:export=p.export(home,str(worker))
        assert Path(export['directory']).resolve()==p.location(home)
        assert not list((dir/'CODEX_HOME').iterdir())
        def probe(enabled):
            with Stdio([str(exe),'app-server','--listen','stdio://'],dir,env) as s:
                s.request('initialize',{'clientInfo':{'name':'orbit_local_test','version':VERSION},'capabilities':{'experimentalApi':True}})
                s.request('initialized',{},True)
                rows=s.request('hooks/list',{'cwds':[str(dir)]})['data']
                assert not any(x['errors'] or x['warnings'] for x in rows)
                hooks=[h for row in rows for h in row['hooks'] if h.get('pluginId')==p.ID]
                expected={k[0].lower()+k[1:] for k in WORK_STATES}
                assert {h['eventName'] for h in hooks}==(expected if enabled else set())
                assert len(hooks)==(6 if enabled else 0)
                for h in hooks:
                    assert h['source']=='plugin' and h['trustStatus']=='untrusted'
                    assert h['handlerType']=='mcpTool' and h['server']==p.SERVER and h['tool']=='orbit_hook'
                    assert h['timeoutSec']==2
                tools=s.request('mcpServerStatus/list',{'detail':'full'})['data']
                services=[t for t in tools if t['name']==p.SERVER]
                assert len(services)==int(enabled)
                if enabled:
                    assert set(services[0]['tools'])=={'orbit_face','orbit_hook','orbit_status'}
                    assert not services[0].get('toolsError')
                print('CODEX_DISCOVERY',len(hooks),'pending review',len(services),'matching MCP')
        with patch.dict(os.environ,env,clear=True), patch.object(p,'default_cli',return_value=exe):
            assert Path(os.environ['CODEX_HOME']).resolve()==dir/'CODEX_HOME'
            assert Path(os.environ['USERPROFILE']).resolve()==dir
            cli=p.commands(exe,home)
            def change(action):
                if packaged:return request('codexPlugin'+action.title())['installed']
                return p.manage(home,str(worker),action,cli)['installed']
            for repeat in range(2):
                assert change('add')
            probe(True)
            for repeat in range(2):
                assert not change('remove')
            probe(False)
            assert not (home/'settings.json').exists()
            check_signals(worker,dir,env,home)
    print('CODEX_PLUGIN_INSTALL_REMOVE_OK')


if __name__=='__main__':
    args=argparse.ArgumentParser()
    args.add_argument('--package',action='store_true')
    args.add_argument('--worker',type=Path)
    opts=args.parse_args()
    path=opts.worker or Path(__file__).resolve().parent.parent/f'outputs/OrbitDesk-{VERSION}-win64/engine/OrbitWorker.exe'
    check(path.resolve(),opts.package)

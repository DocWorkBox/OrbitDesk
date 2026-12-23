"""Opt-in local Codex package. Fixtures only, no real Codex user configuration."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock,patch

from OrbitDesk import worker,events,localplugin as p


class Fixture:
    def __init__(self,root):
        self.calls=[]
        self.catalog=root
        self.source=None
        self.installed=False
        self.enabled=True
        self.fail=None
        self.version=p.VERSION

    def __call__(self,*args):
        self.calls.append(args)
        if args==self.fail:raise p.Failure('PLUGIN_COMMAND')
        if args==('marketplace','list','--json'):
            return dict(marketplaces=[dict(name='unrelated',root=str(self.catalog.parent))]+(
                [] if self.source is None else [dict(name=p.MARKET,root=str(self.source))]))
        if args==('marketplace','add',str(self.catalog)):
            self.source=self.catalog
        elif args==('marketplace','remove',p.MARKET):
            self.source=None
        elif args==('list','-m',p.MARKET,'--json'):
            return dict(installed=[] if not self.installed else [dict(pluginId=p.ID,
                installed=True,enabled=self.enabled,version=self.version,
                source=dict(source='local',path=str(self.catalog/'plugins'/p.NAME)))])
        elif args==('add',p.ID):self.installed=True
        elif args==('remove',p.ID):self.installed=False
        else:raise AssertionError(args)
        return {}


class LocalPluginTests(unittest.TestCase):
    def setUp(self):
        folder=tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root=Path(folder.name)/"示例 ' 用户"
        self.worker=str(self.root/'安装目录'/'engine'/'OrbitWorker.exe')
        self.lab=self.root/'OrbitDesk'
        self.dest=p.location(self.lab)
        self.cli=Fixture(self.dest)
        self.plug=self.dest/'plugins'/p.NAME

    def test_manifest_files_and_readback(self):
        self.assertFalse(self.lab.exists())
        recipe=p.export(self.lab,self.worker)
        self.assertEqual(Path(recipe['directory']),self.dest)
        self.assertIn("示例 '' 用户",recipe['manual'])
        files=sorted(x.relative_to(self.dest).as_posix() for x in self.dest.rglob('*') if x.is_file())
        self.assertEqual(files,sorted(p.package(self.worker)))
        self.assertEqual(len(files),4)
        manifest=json.loads((self.plug/'.codex-plugin/plugin.json').read_text('utf8'))
        self.assertEqual(manifest['hooks'],'./hooks/hooks.json')
        self.assertEqual(manifest['mcpServers'],'./.mcp.json')
        mcp=json.loads((self.plug/'.mcp.json').read_text('utf8'))['mcpServers']
        self.assertEqual(mcp,{p.SERVER:dict(command=self.worker,args=['--mcp'])})
        hooks=json.loads((self.plug/'hooks/hooks.json').read_text('utf8'))['hooks']
        self.assertEqual(set(hooks),set(events.STATES))
        for key,val in hooks.items():
            self.assertEqual(val,[dict(hooks=[dict(type='mcp_tool',server=p.SERVER,
                tool='orbit_hook',timeout=2,input=dict(event=key))])])
        before={x:(self.dest/x).stat().st_mtime_ns for x in files}
        self.assertEqual(p.export(self.lab,self.worker),recipe)
        self.assertEqual(before,{x:(self.dest/x).stat().st_mtime_ns for x in files})

    def test_no_extra_or_modified_files_or_moved_worker(self):
        p.export(self.lab,self.worker)
        with self.assertRaises(p.Failure):p.export(self.lab,self.worker.replace('安装目录','更换目录'))
        extra=self.dest/'unexpected'
        extra.mkdir()
        with self.assertRaises(p.Failure):p.export(self.lab,self.worker)
        extra.rmdir()
        f=self.plug/'hooks/hooks.json'
        f.write_bytes(b'owner change')
        with self.assertRaises(p.Failure):p.export(self.lab,self.worker)
        self.assertEqual(f.read_bytes(),b'owner change')
        with self.assertRaises(p.Failure):p.manage(self.lab,self.worker,'add',self.cli)
        self.assertEqual(self.cli.calls,[])

    def test_unexpected_path_rejected_even_for_manual_commands(self):
        for path in (r'\\host\share\OrbitWorker.exe',r'D:relative\OrbitWorker.exe',
                r'C:\bad\..\engine\OrbitWorker.exe',r'D:\agent\OrbitWorker.exe:exe',
                r'C:\folder with $\engine\OrbitWorker.exe',r'D:\bin\cmd.exe',
                'C:\\folder\nnext\\engine\\OrbitWorker.exe'):
            with self.assertRaises(p.Failure):p.package(path)
        with self.assertRaises(p.Failure):p.location(Path('relative'))
        with self.assertRaises(p.Failure):p.location(Path(r'\\host\share\OrbitDesk'))

    def test_install_remove_idempotent_and_no_trust(self):
        p.export(self.lab,self.worker)
        result=p.manage(self.lab,self.worker,'add',self.cli)
        self.assertTrue(result['installed'])
        p.manage(self.lab,self.worker,'add',self.cli)
        self.assertEqual(self.cli.calls.count(('add',p.ID)),1)
        self.assertEqual(self.cli.calls.count(('marketplace','add',str(self.dest))),1)
        self.assertFalse(p.manage(self.lab,self.worker,'remove',self.cli)['installed'])
        self.assertFalse(p.manage(self.lab,self.worker,'remove',self.cli)['installed'])
        self.assertEqual(self.cli.calls.count(('remove',p.ID)),1)
        self.assertEqual(self.cli.calls.count(('marketplace','remove',p.MARKET)),1)
        self.assertNotIn('trust',str(self.cli.calls))
        self.assertTrue(self.dest.exists())

    def test_conflict_is_untouched(self):
        p.export(self.lab,self.worker)
        self.cli.source=self.root/'different'
        for mode in ('add','remove'):
            with self.assertRaisesRegex(p.Failure,'PLUGIN_CONFLICT'):
                p.manage(self.lab,self.worker,mode,self.cli)
        self.assertEqual(self.cli.calls,[('marketplace','list','--json')]*2)
        self.cli.source=self.dest
        self.cli.installed=True
        self.cli.enabled=False
        with self.assertRaisesRegex(p.Failure,'PLUGIN_DISABLED'):
            p.manage(self.lab,self.worker,'add',self.cli)
        self.assertNotIn(('add',p.ID),self.cli.calls)
        self.cli.version='future'
        with self.assertRaisesRegex(p.Failure,'PLUGIN_CONFLICT'):p.manage(self.lab,self.worker,'remove',self.cli)
        self.assertNotIn(('remove',p.ID),self.cli.calls)

    def test_failing_command_never_cleans_an_unrelated_catalog(self):
        p.export(self.lab,self.worker)
        self.cli.fail=('add',p.ID)
        with self.assertRaises(p.Failure):p.manage(self.lab,self.worker,'add',self.cli)
        self.assertNotIn(('remove',p.ID),self.cli.calls)
        self.assertNotIn(('marketplace','remove',p.MARKET),self.cli.calls)
        self.cli.fail=None
        self.assertTrue(p.manage(self.lab,self.worker,'add',self.cli)['installed'])
        self.cli.fail=('remove',p.ID)
        with self.assertRaises(p.Failure):p.manage(self.lab,self.worker,'remove',self.cli)
        self.assertNotIn(('marketplace','remove',p.MARKET),self.cli.calls)

    def test_catalog_cli_is_fixed_and_verified(self):
        with patch.dict(p.os.environ,{'APPDATA':str(self.lab)}),patch.object(p.subprocess,'run') as runner:
            cli=p.default_cli()
            self.assertTrue(str(cli).endswith(r'bin\codex.exe'))
            self.assertFalse(p.supported(cli))
            cli.parent.mkdir(parents=True)
            cli.write_bytes(b'not a CLI')
            self.assertFalse(p.supported(cli))
            with self.assertRaises(p.Failure):p.commands(cli,self.lab)
            runner.assert_not_called()

    def test_worker_ui_does_not_grant_ambient_install_or_uninstall(self):
        with patch.object(worker,'FROZEN',True),patch.object(worker.sys,'executable',self.worker), \
                patch.object(worker,'ROOT',self.lab),patch.object(worker,'check_desktop',return_value={}), \
                patch.object(p,'commands') as connect,patch.object(p,'supported',return_value=False):
            result=worker.handle({'action':'codexPlugin'})
            self.assertTrue(result['ok'])
            self.assertFalse(result['direct'])
            for act in ('codexPluginAdd','codexPluginRemove'):
                for args in ({},{'confirmed':1},{'confirmed':True,'source':'untrusted'}):
                    self.assertFalse(worker.handle({'action':act,'args':args})['ok'])
            self.assertFalse(worker.handle({'action':'codexPlugin','args':{'source':'other'}})['ok'])
            connect.assert_not_called()
            with patch.object(p,'supported',return_value=True):
                connect.return_value=self.cli
                for action,installed in [('codexPluginAdd',True),('codexPluginRemove',False)]:
                    out=worker.handle(dict(action=action,args={'confirmed':True}))
                    self.assertTrue(out['ok'])
                    self.assertEqual(out['installed'],installed)


if __name__=='__main__':unittest.main()

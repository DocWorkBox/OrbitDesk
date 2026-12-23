import io
import json
import unittest
from unittest.mock import patch
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from OrbitDesk.test_delta import Packages, digest
from OrbitDesk import update_feed, publish_update, releases


class DesktopUpdateTests(Packages):
    def setUp(self):
        super().setUp()
        self.mod=self.need('desktop_update')
        self.key=Ed25519PrivateKey.generate()
        self.enterContext(patch.object(update_feed,'PUBLIC_KEY',publish_update.public(self.key)))
        self.file='OrbitDesk-1.2.3-win64.zip'
        self.doc='OrbitDesk-1.2.3-update.json'
        self.diff='OrbitDesk-1.0.2-to-1.2.3-win64.odp'
        self.blobs=publish_update.bundle('1.2.3',self.new,{'1.0.2':self.old},self.key)
        self.blobs[self.file]=self.new
        self.stage=self.base/('.orbit-next-'+'a'*32)
        self.requested=[]
        self.seen=[]

    def fetch(self,version,name,limit,notify):
        self.assertEqual(version,'1.2.3')
        self.requested.append(name)
        data=self.blobs[name]
        if isinstance(data,Exception):
            raise data
        notify(len(data))
        return data

    def prepare(self,**overrides):
        return self.mod.prepare(self.home,self.stage,'1.0.2','1.2.3',self.fetch,
            lambda phase,value,total:self.seen.append((phase,value,total)),**overrides)

    def test_verified_patch_and_explicit_progress_no_full_or_replacement(self):
        row=self.prepare()
        self.assertEqual(self.requested,[self.doc,self.diff])
        self.assertEqual(row,dict(old=self.origin,new=self.target,method="delta"))
        self.assertTrue({'check','delta','rebuild','verify','stage'}<={p for p,v,t in self.seen})
        self.assertEqual(digest((self.stage/'OrbitDesk.package').read_bytes()),self.target)
        self.assertTrue((self.home/'old.txt').is_file())
        self.assertFalse((self.stage/'old.txt').exists())

    def test_unavailable_patch_and_invalid_patch_fall_back_once(self):
        for trial,problem in enumerate([OSError(),b'bad',self.mod.DownloadError()]):
            with self.subTest(problem=problem):
                self.stage=self.base/('.orbit-next-'+str(trial)*32)
                self.requested.clear()
                self.blobs[self.diff]=problem
                result=self.prepare()
                self.assertEqual(result["method"],"full")
                self.assertEqual(self.requested,[self.doc,self.diff,self.file])
                self.assertIn('fallback',[p for p,v,t in self.seen])
                self.assertEqual((self.stage/'ui/index.html').read_bytes(),self.b['ui/index.html'])

    def test_signature_failure_never_downgrades_trust_to_full_download(self):
        self.blobs[self.doc]=self.blobs[self.doc].replace(b'1.2.3',b'9.9.9')
        with self.assertRaises(update_feed.Untrusted): self.prepare()
        self.assertEqual(self.requested,[self.doc])
        self.assertFalse(self.stage.exists())

    def test_missing_patch_full_integrity_and_interruption(self):
        self.blobs.update(publish_update.bundle('1.2.3',self.new,{},self.key))
        self.blobs[self.file]=self.new[:-5]+bytes(5)
        with self.assertRaises(self.mod.Damaged): self.prepare()
        self.assertEqual(self.requested,[self.doc,self.file])
        self.assertFalse(self.stage.exists())
        self.blobs[self.file]=self.new
        self.assertEqual(self.prepare()['method'],'full')

    def test_cancel_during_patch_does_not_download_full(self):
        self.blobs[self.diff]=self.mod.Cancelled()
        with self.assertRaises(self.mod.Cancelled): self.prepare()
        self.assertEqual(self.requested,[self.doc,self.diff])
        self.assertFalse(self.stage.exists())

    def test_unsafe_install_folder_stays_intact(self):
        (self.home/'notes.txt').write_bytes(b'personal')
        with self.assertRaises(self.mod.LocalChanges): self.prepare()
        self.assertFalse(self.requested)
        self.assertEqual((self.home/'notes.txt').read_bytes(),b'personal')

    def test_refuse_old_version_injected_job_paths_and_mismatch(self):
        for payload in ({'id':'a'*32,'version':'1.2.3','root':'any'},
                        {'id':'../'+'a'*29,'version':'1.2.3'},
                        {'id':'b'*32,'version':'1.2.2'}, {'id':'b'*32,'version':'1.0.1'}):
            with self.assertRaises(self.mod.Outdated):
                self.mod.validate(payload,'1.0.2',{'pcNew':True,'pc':'1.2.3'})
        valid={'id':'a'*32,'version':'1.2.3'}
        self.assertEqual(self.mod.validate(valid,'1.0.2',{'pcNew':True,'pc':'1.2.3'}),('a'*32,'1.2.3'))

    def test_no_untrusted_redirects_or_response_overflow(self):
        for url in ('http://github.com/a','https://github.com@invalid.test/a',
                    'https://release-assets.githubusercontent.com.example.org/file',
                    'https://127.0.0.1:8443/file','https://github.com:4545/name',
                    'file:///test','https://github.com/a\nbad','https://example.com/'):
            with self.assertRaises(self.mod.DownloadError):
                self.mod.endpoint(url)
        self.assertEqual(self.mod.endpoint('https://release-assets.githubusercontent.com/p?a=b'),
                         ('release-assets.githubusercontent.com','/p?a=b'))
        with self.assertRaises(self.mod.DownloadError):
            self.mod.read_body(io.BytesIO(b'long body'),3,lambda n: None)
        self.assertEqual(self.mod.read_body(io.BytesIO(b'abc'),3,lambda n: None),b'abc')

    def test_release_must_be_public_stable_and_still_current(self):
        def meta(draft=False,pre=False):
            return dict(tag_name='v1.2.3',prerelease=pre,draft=draft,
                        assets=[dict(name=n,size=len(v),state="uploaded") for n,v in self.blobs.items()])
        for listing in [[meta(True)], [meta(False,True)], [], [dict(meta(),assets=[])] ]:
            with self.assertRaises(self.mod.Outdated):
                self.mod.available(json.dumps(listing).encode(),'1.2.3')
        self.mod.available(json.dumps([meta()]).encode(),'1.2.3')
        row=meta()
        row['assets']=[a for a in row['assets'] if a['name']!=self.doc]
        with self.assertRaises(self.mod.Manual):self.mod.available(json.dumps([row]).encode(),'1.2.3')

if __name__=='__main__':
    unittest.main()

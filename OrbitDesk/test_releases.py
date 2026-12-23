"""Offline release contract. No network or real user profile."""
from pathlib import Path
import json
import tempfile
import unittest
from unittest.mock import Mock,patch
from OrbitDesk import releases as channel, band

REPO="DocWorkBox/OrbitDesk"
NOW=1900000000

def build(pc="1.0.8",pet=2,**kw):
    assets=[]
    if pc:
        assets.extend([f"OrbitDesk-{pc}-win64.zip",f"OrbitDesk-Setup-{pc}-x64.exe"])
    if pet:assets.append(f"OrbitPet-V{pet}.rpk")
    d=dict(tag_name='v'+pc if pc else f'pet-v{pet}',prerelease=False,draft=False,
           body="never retained",assets=[dict(name=a,size=800,state="uploaded",browser_download_url="https://junk.invalid") for a in assets])
    d.update(kw)
    return d

class ChannelTests(unittest.TestCase):
    def setUp(self):
        t=tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.root=Path(t.name)
        self.grab=Mock(return_value=(200,'"one"',json.dumps([build()]).encode()))
        self.auth=patch.object(channel,'fetch',self.grab)
        self.auth.start()
        self.addCleanup(self.auth.stop)

    def save(self,auto=True):
        return channel.save(self.root,auto,now=NOW)

    def run_check(self,now=NOW,auto=False):
        return channel.check(self.root,background=auto,now=now)

    def test_clean_profile_has_fixed_origin_but_does_not_poll_until_opted_in(self):
        initial=channel.info(self.root,now=NOW)
        self.assertEqual(initial['repo'],REPO)
        self.assertFalse(initial['due'] or initial['auto'])
        self.run_check(auto=True)
        self.assertEqual(list(self.root.iterdir()),[])
        self.grab.assert_not_called()
        result=self.run_check()
        self.assertTrue(result['pcNew'] and result['petNew'])
        self.assertEqual(result['checked'],NOW)
        self.assertEqual(result['pc'],'1.0.8')
        self.assertEqual(result['pet'],2)
        self.grab.assert_called_once_with(REPO,'')
        disk=(self.root/channel.NAME).read_text('utf8')
        for item in ('retained','invalid','http','browser','body','tag_name'):
            self.assertNotIn(item,disk)

    def test_only_the_built_in_repository_can_be_contacted(self):
        self.assertEqual(channel.REPOSITORY,REPO)
        with self.assertRaises(ValueError):self.save(1)
        self.save(auto=True)
        file=self.root/channel.NAME
        cache=json.loads(file.read_bytes())
        for repo in ('user/r','a/../b','https://elsewhere','foo/other',None,{},'abc/abc'):
            file.write_text(json.dumps(dict(cache,repo=repo)),encoding='utf8')
            view=self.run_check(auto=True)
            self.assertFalse(view['auto'] or view['due'])
            self.assertEqual(view['repo'],REPO)
        self.grab.assert_not_called()

    def test_opt_in_conditional_check_once_per_day(self):
        self.assertTrue(self.save()['due'])
        self.run_check(auto=True)
        self.run_check(NOW+86399,True)
        self.grab.assert_called_once_with(REPO,'')
        self.grab.return_value=(304,'',b'')
        second=self.run_check(NOW+86400,True)
        self.grab.assert_called_with(REPO,'"one"')
        self.assertEqual(second['pc'],'1.0.8')
        self.assertEqual(second['checked'],NOW+86400)
        self.assertFalse(second['due'])
        self.assertTrue(second['pcNew'])
        self.assertFalse(self.save(False)['auto'])
        self.assertEqual(channel.info(self.root)['repo'],REPO)

    def test_neither_cross_repo_nor_stale_cache_can_claim_new_update(self):
        self.save()
        self.run_check()
        saved=self.root/channel.NAME
        saved.write_text(json.dumps(dict(json.loads(saved.read_bytes()),repo='other/name')),encoding='utf8')
        d=channel.info(self.root,now=NOW)
        self.assertIsNone(d['pc'])
        self.grab.return_value=(304,'',b'')
        self.assertEqual(self.run_check()['problem'],'format')
        self.grab.assert_called_with(REPO,'')
        self.grab.return_value=(200,'',json.dumps([build()]).encode())
        self.run_check()
        self.grab.side_effect=OSError("do not echo")
        d=self.run_check(NOW+86400)
        self.assertEqual(d["problem"],"network")
        self.assertFalse(d["pcNew"] or d['petNew'] or d["due"])
        self.assertEqual(d["checked"],NOW)
        self.assertNotIn("echo",str(d))

    def test_stable_compares_numbers_and_assets_separately(self):
        self.save()
        rows=[build('1.2.0',2),build('1.11.0',1),build(None,12),build("1.12.0",13,prerelease=True),
              build("1.17.8",25,draft=True),build("1.20.8",22,tag_name="v1.20.8-rc1"),
              build('2.0.0',20,assets=[]),build('2.0.1',22,tag_name="pet-v3"),build('1.60.0',23,tag_name='v2.2.1'),
              build('1.55.0',18,assets=[dict(name="OrbitDesk-1.55.0-win64.zip",state="new",size=250)])]
        self.grab.return_value=(200,'',json.dumps(rows).encode())
        result=self.run_check()
        self.assertEqual((result["pc"],result["pet"]),("1.11.0",12))
        self.assertTrue(result['pcNew'] and result['petNew'])
        self.grab.return_value=(200,'',json.dumps([build('0.9.9',1),build('1.0.0',None)]).encode())
        d=self.run_check()
        self.assertEqual((d["pc"],d["pet"]),("1.0.0",1))
        self.assertFalse(d['pcNew'] or d['petNew'])
        self.grab.return_value=(200,'',json.dumps([build(None,2)]).encode())
        d=self.run_check()
        self.assertTrue(d['petNew'] and not d["pcNew"])
        self.grab.return_value=(200,'',json.dumps([build('1.9.0',None)]).encode())
        d=self.run_check()
        self.assertTrue(d['pcNew'] and not d["petNew"])

    def test_semantic_pet_patches_and_legacy_tags_rank_numerically(self):
        self.save()
        for rows,expected,new in [
                ([build(None,'1.0.1')],'1.0.1',False),
                ([build('1.0.0','1.0.2'),build(None,'1.0.10'),build(None,'1.0.11',draft=True),build(None,1)],'1.0.10',True),
                ([build('1.0.0','1.9.2'),build(None,2)],2,True),
                ([build(None,'1.0.2'),build(None,'1.0.3',tag_name='pet-v1.0.4')],'1.0.2',False),
                ([build(None,'1.0.3')],'1.0.3',True),
                ([build(None,'1.0.7-beta'),build(None,'1.0.01'),build(None,'1.4'),build(None,'0.2.2')],None,False)]:
            self.grab.return_value=(200,'"current"',json.dumps(rows).encode())
            result=self.run_check()
            self.assertEqual(result['pet'],expected)
            self.assertEqual(result['petNew'],new)
            self.assertEqual(channel.info(self.root,now=NOW)['petNew'],new)
            self.grab.return_value=(304,'',b'')
            self.assertEqual(self.run_check()['petNew'],new)
        self.assertEqual(channel.PET_VERSION,channel.version(band.dry_run()['release'][1:]))

    def test_no_release_is_not_reported_up_to_date(self):
        self.save()
        for code,body,problem in [(200,b'[]','empty'),(200,b'null','format'),(200,b'\xff','format'),
                                  (302,b'','service'),(429,b'','limit'),(404,b'','not_found'),(403,b'','limit')]:
            self.grab.return_value=(code,'',body)
            d=self.run_check()
            self.assertEqual(d["problem"],problem)
            self.assertFalse(d['pcNew'] or d['petNew'])

    def test_local_corruption_does_not_trigger_network(self):
        self.save()
        for data in (b'{',b'[]',b'X'*4200,b'{"repo":"xxx/a","auto":"yes"}',
                     b'{"repo":"xxx/a","auto":true,"etag":"\\r\\nbad"}'):
            (self.root/channel.NAME).write_bytes(data)
            self.assertFalse(self.run_check(auto=True)['due'])
        self.grab.assert_not_called()

    def test_late_response_cannot_restore_disabled_preferences(self):
        self.save()
        def reply(*args):
            self.save(False)
            return (200,'"one"',json.dumps([build()]).encode())
        self.grab.side_effect=reply
        self.assertFalse(self.run_check()['auto'])
        self.assertIsNone(channel.info(self.root)['pc'])

    def test_transport_is_bounded_and_does_not_follow_links(self):
        self.auth.stop()
        with patch.object(channel.http.client,"HTTPSConnection") as open_conn:
            transport=open_conn.return_value
            response=transport.getresponse.return_value
            response.status=200
            response.getheader.return_value='"good"'
            response.read.return_value=b'[]'
            self.assertEqual(channel.fetch(REPO,'"saved"'),(200,'"good"',b'[]'))
            self.assertEqual(open_conn.call_args.args[0],'api.github.com')
            self.assertLessEqual(open_conn.call_args.kwargs['timeout'],10)
            self.assertEqual(transport.request.call_args.args,('GET','/repos/DocWorkBox/OrbitDesk/releases?per_page=30'))
            headers=transport.request.call_args.kwargs["headers"]
            self.assertEqual(headers["If-None-Match"],'"saved"')
            self.assertFalse(any(k.lower() in ('authorization','cookie') for k in headers))
            response.read.assert_called_with(channel.MAX_BODY+1)
            self.assertTrue(transport.close.called)
            response.read.return_value=b'x'*(channel.MAX_BODY+1)
            with self.assertRaises(ValueError):channel.fetch(REPO,'')
            response.status=302
            self.assertEqual(channel.fetch(REPO,'')[0],302)
            self.assertEqual(transport.request.call_count,3)
            for other in ('../other','somebody/OrbitDesk','DocWorkBox/other'):
                with self.assertRaises(ValueError):channel.fetch(other,'')
            self.assertEqual(transport.request.call_count,3)

if __name__=="__main__":unittest.main()

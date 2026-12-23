"""Unattended tests for the account provider. All addresses and data are synthetic."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase, mock
import os

from . import owner_login as login
from .owner import Stop


class ProviderTests(TestCase):
    def test_trust_only_https_and_the_indicated_host(self):
        base = "https://account.xiaomi.com/longPolling/loginUrl"
        self.assertTrue(login.allowed_request("GET", base))
        for fake in (base.replace("https:", "http:"), base.replace("xiaomi.com", "xiaomi.com.invalid"),
                     base.replace("account", "name@account"), base.replace(".com", ".com:555"),
                     "https://account.xiaomi.com\\@example.test/",
                     "file:///tmp/abc", "data:text/html,foo", "https://127.0.0.1/",
                     "https://hlth.io.mi.com/app/v1/profile", "https://example.invalid/"):
            self.assertFalse(login.allowed_request("GET", fake))
        self.assertFalse(login.allowed_request("POST", base))
        self.assertTrue(login.allowed_request("POST", login.DEVICES))
        self.assertFalse(login.allowed_request("POST", login.DEVICES+"?other=1"))
        self.assertFalse(login.allowed_request("PUT", login.DEVICES))

    def test_ignore_wrong_country_and_error_payload(self):
        self.assertEqual(login.device_rows(dict(code=0,result=dict(list=[]))),[])
        for p in ({},{"code":-1,"result":{"list":[]}},{"code":False,"result":{"list":[]}},
                  {"code":0,"result":[]},{"code":0,"result":{"list":["bad"]}},
                  {"code":0,"result":{"list":[{}]*51}},{"code":0,"result":{"list":[],"has_more":True}}):
            with self.assertRaises(Stop):
                login.device_rows(p)

    def test_no_redirect_session_refresh_or_fallback_after_failure(self):
        class Fault(Exception):
            pass
        page=mock.Mock()
        service=mock.Mock(side_effect=Fault("private"))
        with self.assertRaises(Stop) as exc:
            login.run_once(page, service, mock.Mock())
        self.assertNotIn("private",str(exc.exception))
        service.assert_called_once_with(page)

    def test_no_other_region_queried(self):
        page=mock.Mock()
        lookup=mock.Mock()
        with self.assertRaises(Stop):
            login.run_once(page, lambda _:mock.Mock(region="us"), lookup)
        lookup.assert_not_called()

    def test_one_login_and_one_read(self):
        session=mock.Mock(region="cn")
        lookup=mock.Mock(return_value=dict(code=0,result=dict(list=[])))
        enter=mock.Mock(return_value=session)
        self.assertEqual(login.run_once(None,enter,lookup),[])
        lookup.assert_called_once_with(session)
        enter.assert_called_once_with(None)


class NativeStorageTests(TestCase):
    @classmethod
    def setUpClass(cls):
        from . import enroll
        cls.enroll = enroll

    def test_real_dpapi_synthetic_record_and_overwrite_protection(self):
        if os.name != "nt":
            self.skipTest("Windows")
        from .windows import Device
        addr=0x0200000001AF
        target=Device(addr,False,False,False)
        sample=bytes(range(16))
        with TemporaryDirectory() as root, mock.patch.dict(os.environ, LOCALAPPDATA=root):
            e=self.enroll
            e.store_verified_owner(target.identifier,addr,sample)
            path,pending=e._paths(target.identifier)
            self.assertTrue(path.exists())
            self.assertFalse(pending.exists())
            self.assertNotIn(sample.hex().encode("ascii"),path.read_bytes())
            original=path.read_bytes()
            with self.assertRaises(e.BandError):
                e.store_verified_owner(target.identifier,addr,bytes([1])*16)
            self.assertEqual(path.read_bytes(), original)

    def test_wrong_device_never_saved(self):
        with TemporaryDirectory() as root, mock.patch.dict(os.environ, LOCALAPPDATA=root):
            with self.assertRaises(self.enroll.BandError):
                self.enroll.store_verified_owner("2"*16,0x0200000001AF,bytes(range(16)))
            self.assertEqual(list(Path(root).iterdir()),[])

"""Exercise the pinned SDK with a synthetic account. No network or real devices."""
from __future__ import annotations

from base64 import b64encode
import io
import json
import os
import socket
from unittest import mock, TestCase, skipUnless
from urllib.parse import urlsplit

from OrbitDesk.band import owner, owner_login
from OrbitDesk.band.test_owner import row, PAGE, FIRST_ID

try:
    import requests
    import mifit.auth.qr
    import mifit.crypto
except ImportError:
    requests = None

POLL = "https://lp.account.xiaomi.com/longPolling/synthetic"
FINISH = "https://sts-hlth.io.mi.com/healthapp/sts"
START = "https://account.xiaomi.com/longPolling/loginUrl"
PRIVATE = "PRIVATE_OWNER_TEST"
REQUIRED = os.environ.get("ORBIT_SDK_REQUIRED") == "1"
if REQUIRED and not requests:
    raise RuntimeError("Pinned SDK missing")


@skipUnless(requests, "Run inside the reproducible build with the staged SDK")
class VendorFlow(TestCase):
    def setUp(self):
        self.calls = []
        self.login_queries = []
        self.url = PAGE
        self.poll = POLL
        self.poll_result = dict(code=0,userId="100",cUserId="owner-example",nonce=12,
                                passToken=PRIVATE,ssecurity=b64encode(bytes(16)).decode(),location=FINISH)
        self.fail_service = False
        self.large = False
        self.redirect = False
        for patcher in (mock.patch.object(requests.adapters.HTTPAdapter,"send",self.respond),
                        mock.patch.object(socket,"getaddrinfo",side_effect=AssertionError("No DNS")),
                        mock.patch.object(socket.socket,"connect",side_effect=AssertionError("No socket")),
                        mock.patch.object(mifit.crypto,"decrypt_response_payload",
                            return_value=dict(code=0,result=dict(list=[row()])))):
            patcher.start()
            self.addCleanup(patcher.stop)

    def respond(self,request,**kw):
        p = urlsplit(request.url)
        uri = p.scheme+"://"+p.netloc+p.path
        self.calls.append((request.method,uri))
        self.assertIs(kw["verify"],True)
        self.assertFalse(kw["proxies"])
        reply = requests.Response()
        reply.request=request
        reply.url=request.url
        reply.status_code=200
        if uri==START:
            self.login_queries.append(p.query)
            result=dict(code=0,loginUrl=self.url,qr=getattr(self,"picture","synthetic"),lp=self.poll)
        elif uri=="https://account.xiaomi.com/pass/qr/login":
            reply.headers["Content-Type"]=self.mime
            reply.raw=io.BytesIO(self.image)
            return reply
        elif uri==POLL or uri=="https://c3.lp.account.xiaomi.com/lp/synthetic":
            result=self.poll_result
        elif uri==FINISH:
            result={}
            reply.cookies.set("serviceToken","temporary-test")
            reply.cookies.set("unrecognized","test_cookie")
            reply.status_code=302
            reply.headers["Location"]="https://unused.invalid/redirect"
        elif uri==owner_login.DEVICES:
            result={}
            if self.fail_service:reply.status_code=403
            if self.redirect:
                reply.status_code=302
                reply.headers["Location"]="https://unused.invalid/redirect"
            self.assertIsNotNone(request.body)
            self.assertNotIn(PRIVATE,repr(request.headers))
            self.assertNotIn("test_cookie",repr(request.headers))
        else:
            raise AssertionError("Unapproved target")
        reply.raw=io.BytesIO(b"x"*1048577 if self.large else json.dumps(result).encode())
        return reply

    def run_case(self,scan=False):
        check=mock.Mock()
        save=mock.Mock()
        flow=owner.Flow(lambda show:owner_login.run_once(show,owner_login._login,owner_login._bound),
                        check,save,lambda _:True,lambda:True,fetch_qr=owner_login.fetch_qr)
        start=dict(command="review",consent=True,target=FIRST_ID)
        if scan:start["presentation"]="qr"
        inp=io.BytesIO((json.dumps(start)+"\n").encode())
        out=io.BytesIO()
        result=owner.serve(flow,inp,out)
        self.assertNotIn(PRIVATE.encode(),out.getvalue())
        self.assertNotIn(b"temporary-test",out.getvalue())
        self.assertNotIn(b"PRIVATE_ALIAS",out.getvalue())
        check.assert_not_called()
        save.assert_not_called()
        return result,[json.loads(line) for line in out.getvalue().splitlines()]

    def use_code(self):
        self.url="https://c3.account.xiaomi.com/longPolling/login?sid=miothealth&ticket=synthetic"
        self.poll="https://c3.lp.account.xiaomi.com/lp/synthetic"
        self.picture="https://account.xiaomi.com/pass/qr/login?ticket=synthetic&sid=miothealth"
        self.image=b"\x89PNG\r\n\x1a\n"+(13).to_bytes(4,"big")+b"IHDR"+(260).to_bytes(4,"big")*2+b"synthetic"
        self.mime="image/png"

    def test_native_picture_uses_exact_session_without_web_login(self):
        self.use_code()
        status,events=self.run_case(True)
        self.assertEqual(status,0)
        self.assertEqual(self.login_queries,["sid=miothealth&_json=true"])
        self.assertEqual(events,[dict(event="qr",png=b64encode(self.image).decode("ascii")),
                                 dict(event="matched",suffix="01AF")])
        self.assertEqual(self.calls[1],("GET","https://account.xiaomi.com/pass/qr/login"))
        self.assertEqual(len(self.calls),5)

    def test_unrelated_qr_not_fetched(self):
        self.use_code()
        for old,new in (("synthetic","mismatch"),("miothealth","other"),("account.xiaomi.com","mock.invalid"),
                        ("pass/qr","other"),("https:","http:"),("sid=","ticket=t&sid=")):
            self.use_code()
            self.calls.clear()
            self.picture=self.picture.replace(old,new)
            self.assertEqual(self.run_case(True)[1],[dict(event="failed",error="QR_REJECTED")])
            self.assertEqual(len(self.calls),1)

    def test_non_picture_fails_closed(self):
        for mime,image in (("text/html",None),("image/png",b"fake"),("image/png",b"."*12288)):
            self.use_code()
            self.calls.clear()
            self.mime=mime
            if image is not None:self.image=image
            self.assertEqual(self.run_case(True)[1],[dict(event="failed",error="QR_REJECTED")])
            self.assertEqual(len(self.calls),2)

    def test_callback_origin_reports_distinct_error(self):
        self.poll_result["location"]="https://other.invalid/healthapp/sts"
        self.assertEqual(self.run_case()[1][-1],dict(event="failed",error="SERVICE_REFUSED"))
        self.assertEqual(len(self.calls),2)

    def test_one_owner_lookup_no_follow_or_device_change(self):
        status, replies=self.run_case()
        self.assertEqual(self.calls,[("GET",START),("GET",POLL),("GET",FINISH),("POST",owner_login.DEVICES)])
        self.assertEqual(replies,[dict(event="page",url=PAGE),dict(event="matched",suffix="01AF")])
        self.assertEqual(status,0)

    def test_user_facing_login_must_not_request_an_api_response(self):
        self.assertEqual(self.run_case()[0],0)
        self.assertEqual(self.login_queries,["sid=miothealth"])

    def test_extra_confirmation_does_not_continue(self):
        self.poll_result=dict(code=0,securityStatus=2,notificationUrl="/verify")
        self.assertEqual(self.run_case()[1][-1],dict(event="failed",error="EXTRA_CHECK"))
        self.assertEqual(len(self.calls),2)

    def test_mainland_cluster_and_associated_poll(self):
        self.url="https://c3.account.xiaomi.com/longPolling/login?synthetic=1"
        self.poll="https://c3.lp.account.xiaomi.com/lp/synthetic"
        status,replies=self.run_case()
        self.assertEqual(replies,[dict(event="page",url=self.url),dict(event="matched",suffix="01AF")])
        self.assertEqual(status,0)
        self.assertEqual(len(self.calls),4)

    def test_mismatched_cluster_rejected_before_waiting(self):
        self.url="https://c3.account.xiaomi.com/longPolling/login?synthetic=1"
        self.poll="https://ak.lp.account.xiaomi.com/lp/synthetic"
        self.assertEqual(self.run_case()[1][-1],dict(event="failed",error="POLL_REFUSED"))
        self.assertEqual(len(self.calls),1)

    def test_refuse_wrong_poll_origin_before_http(self):
        self.poll="https://lp.account.xiaomi.com.example.invalid/login"
        self.assertEqual(self.run_case()[1][-1],dict(event="failed",error="POLL_REFUSED"))
        self.assertEqual(len(self.calls),1)

    def test_no_fallback_to_account_or_private_data(self):
        self.fail_service=True
        self.assertEqual(self.run_case()[1][-1],dict(event="failed",error="NOT_GRANTED"))
        self.assertEqual(len(self.calls),4)
        mifit.crypto.decrypt_response_payload.assert_not_called()

    def test_refuse_service_redirect(self):
        self.redirect=True
        self.assertEqual(self.run_case()[1][-1],dict(event="failed",error="INVENTORY_REFUSED"))
        self.assertEqual(len(self.calls),4)
        mifit.crypto.decrypt_response_payload.assert_not_called()

    def test_large_reply_is_not_accepted(self):
        self.large=True
        self.assertEqual(self.run_case()[1], [dict(event="failed",error="BAD_RESULT")])
        self.assertEqual(len(self.calls),1)

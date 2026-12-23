"""Optional mainland-China owner login via the upstream, MIT-licensed mifit SDK.

No CLI, saved user sessions, desktop browser profile, renewal, account
analytics or general-purpose transport are exposed to the application.
Only called inside the one-use process for the native owner window.
"""
from __future__ import annotations

from dataclasses import replace
import json
import logging
import os
from urllib.parse import parse_qs, urlsplit

from .owner import Stop, MAX_ITEMS, LOGIN_HOSTS, login_origin

DEVICES = "https://hlth.io.mi.com/app/v1/source/get_source_list"
WEB_ENTRY = "https://account.xiaomi.com/longPolling/loginUrl?sid=miothealth"


def allowed_request(method, url, *, poll_host=None):
    if (type(url) is not str or not url.isascii() or len(url) > 8192 or "\\" in url
            or any(ord(c) <= 32 or ord(c) == 127 for c in url)):
        return False
    if method == "POST":
        return url == DEVICES
    if method != "GET":
        return False
    try:
        u = urlsplit(url)
        if (u.scheme != "https" or u.fragment or not u.path.startswith("/")
                or u.path.startswith("//") or ".." in u.path):
            return False
        if u.netloc == "account.xiaomi.com":
            return u.path == "/longPolling/loginUrl"
        if u.netloc == "sts-hlth.io.mi.com":
            return u.path == "/healthapp/sts"
        if poll_host not in LOGIN_HOSTS.values() or u.netloc != poll_host:
            return False
        return u.path.startswith("/lp/") or u.path.startswith("/longPolling/")
    except (UnicodeError, ValueError):
        return False


def device_rows(payload):
    if (type(payload) is not dict or type(payload.get("code")) is not int
            or payload["code"] not in (0,200) or type(payload.get("result")) is not dict):
        raise Stop("NOT_GRANTED")
    result = payload["result"]
    rows = result.get("list")
    if (type(rows) is not list or len(rows) > MAX_ITEMS or any(type(r) is not dict for r in rows)
            or result.get("has_more") or result.get("hasMore")):
        raise Stop("BAD_RESULT")
    return rows


def run_once(show, login, lookup):
    try:
        session = login(show)
        if session.region != "cn":
            raise Stop("REGION")
        return device_rows(lookup(session))
    except Stop:
        raise
    except Exception:
        # Never present third-party exceptions, URLs or response bodies.
        raise Stop("NETWORK") from None


def same_picture(page,png):
    """Check the exact image issued for this login, never an arbitrary URL."""
    if not login_origin(page) or not login_origin(png):return False
    try:
        a,b=urlsplit(page),urlsplit(png)
        if (a.path!="/longPolling/login" or b.netloc!="account.xiaomi.com" or
                b.path!="/pass/qr/login" or a.fragment or b.fragment):return False
        q=parse_qs(a.query,keep_blank_values=True,max_num_fields=24)
        r=parse_qs(b.query,keep_blank_values=True,max_num_fields=24)
        tickets=q.get("ticket",[])
        return (q.get("sid")==r.get("sid")==["miothealth"] and len(tickets)==1 and
                0<len(tickets[0])<=2048 and tickets==r.get("ticket"))
    except (ValueError,UnicodeError):return False


def _https(*,scan=False):
    import requests

    class Limited(requests.Session):
        def __init__(self):
            super().__init__()
            self.trust_env = False
            self.poll_host = None
            self.image = None
            self.phase = "PAGE_REFUSED"
            self.headers.update({"User-Agent": "OrbitDesk/0.25 (Windows; owner device import)"})
            self.mount("https://", requests.adapters.HTTPAdapter(max_retries=0))

        def resolve_redirects(self, *args, **kwargs):
            # Even when allow_redirects=False, requests normally prepares the
            # next request and consumes the redirect body without a size bound.
            # The SDK needs only the first STS response, never a new target.
            return iter(())

        def get(self, url, **kwargs):
            # mifit 0.4.1 prepares a QR for an app. Its JSON preference also
            # propagates to the interactive serviceLogin page. Ask for the
            # web presentation at creation only. Never edit issued URLs,
            # callbacks, the poll or any user validation step.
            if not scan and url == WEB_ENTRY + "&_json=true" and self.poll_host is None:
                url = WEB_ENTRY
            return super().get(url, **kwargs)

        def send(self, request, **kwargs):
            image=scan and request.method=="GET" and self.image is not None and request.url==self.image
            if not image and not allowed_request(request.method, request.url, poll_host=self.poll_host):
                raise Stop(self.phase)
            kwargs.update(allow_redirects=False, stream=True, verify=True, proxies={})
            response = super().send(request, **kwargs)
            try:
                # The SDK uses the first response of the STS callback.
                if image and (response.status_code!=200 or
                        response.headers.get("Content-Type","").split(";")[0].strip().lower()!="image/png"):
                    raise Stop("QR_REJECTED")
                if response.is_redirect and urlsplit(request.url).netloc != "sts-hlth.io.mi.com":
                    raise Stop(self.phase)
                if response.status_code in (401, 403, 429):
                    raise Stop("NOT_GRANTED")
                if response.status_code >= 400:
                    raise Stop("NETWORK")
                if not response._content_consumed:
                    data = bytearray()
                    for chunk in response.iter_content(8192 if image else 16384):
                        if len(data) + len(chunk) > (11264 if image else 1024*1024):
                            raise Stop("QR_REJECTED" if image else "BAD_RESULT")
                        data.extend(chunk)
                    response._content = bytes(data)
                    response._content_consumed = True
                if self.phase=="POLL_REFUSED":self.phase="SERVICE_REFUSED"
                return response
            finally:
                response.close()

    return Limited()


def _login(show,*,scan=False):
    from mifit.auth.qr import login_qr
    from mifit.errors import NotificationRequiredError
    # Explicit country prevents regional discovery using health data.
    with _https(scan=scan) as http:
        def page(url, image_url):
            if http.poll_host is not None or not login_origin(url):
                raise Stop("PAGE_REFUSED")
            # Bind the long poll to the same vendor cluster as this login.
            # Do not accept arbitrary subdomains, redirects or a query-chosen host.
            http.poll_host = LOGIN_HOSTS[urlsplit(url).netloc]
            if scan:
                if not same_picture(url,image_url):raise Stop("QR_REJECTED")
                http.phase="QR_REJECTED"
                http.image=image_url
                try:
                    with http.get(image_url,timeout=(5,8),allow_redirects=False) as reply:
                        show(reply.content)
                finally:
                    http.image=None
            else:
                show(url)
            http.phase="POLL_REFUSED"

        try:
            account = login_qr(http=http, on_qr=page, country="CN")
        except NotificationRequiredError:
            raise Stop("EXTRA_CHECK") from None
        finally:
            http.cookies.clear()
        if not account.is_valid():
            raise Stop("NOT_GRANTED")
        # Drop account-wide renewal material before the sole service read.
        return replace(account, pass_token="", device_id="", extra_cookies={})


def _bound(session):
    """Fixed POST for the signed-in owner's active devices. No health-data APIs."""
    from mifit.transport import Transport
    from mifit.crypto import generate_nonce, encrypt_query_params, decrypt_response_payload

    # The SDK's general transport exposes GET, while the wearable inventory
    # uses POST. Reuse its typed session, headers and request protection.
    with _https() as http:
        http.phase="INVENTORY_REFUSED"
        client = Transport(session, http=http, renew=None, max_renewals=0)
        nonce = generate_nonce()
        query = json.dumps({"page_size": MAX_ITEMS, "status":1}, separators=(",", ":"))
        data = encrypt_query_params(method="POST", path=urlsplit(DEVICES).path, params={"data":query},
                                    nonce=nonce, ssecurity=session.ssecurity)
        reply = http.post(DEVICES, data=data, headers=client._headers(), timeout=(8,15),
                          allow_redirects=False)
        if reply.status_code != 200:
            raise Stop("NOT_GRANTED")
        return decrypt_response_payload(reply.text, nonce, session.ssecurity)


def fetch_bound(show):
    # This helper is short-lived. Never inherit SSL debugging output or let
    # third-party libraries write account data to the worker diagnostics.
    os.environ.pop("SSLKEYLOGFILE",None)
    logging.disable(logging.CRITICAL)
    return run_once(show, _login, _bound)


def fetch_qr(show):
    """Supply an in-memory vendor PNG only to the requesting native window."""
    os.environ.pop("SSLKEYLOGFILE",None)
    logging.disable(logging.CRITICAL)
    return run_once(show, lambda present:_login(present,scan=True), _bound)

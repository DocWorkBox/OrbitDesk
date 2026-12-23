"""Offline first-use coverage. No account, radio or network needed."""
from io import BytesIO
import json
import unittest
from unittest.mock import Mock
from . import owner
from .windows import Device
from . import BandError

FIRST = "02:00:00:00:01:AF"
SECOND = "02:00:00:00:2B:3C"
FIRST_ID = Device(0x0200000001AF, False, False, False).identifier
SECOND_ID = Device(0x020000002B3C, False, False, False).identifier
PRODUCT = "miwear.watch.n66nfc"
PAGE = "https://account.xiaomi.com/desktop/test?id=synthetic"


def row(a=FIRST, model=PRODUCT):
    return dict(model=model, name="PRIVATE_ALIAS", detail=dict(
        mac=a, encrypt_key="ab" * 16, sn="PRIVATE_SERIAL", token="PRIVATE_LOGIN"))


class SessionTests(unittest.TestCase):
    def setUp(self):
        self.clock = [1.]
        self.device = row()
        self.rows = [self.device]
        self.get_calls = 0
        self.checker = Mock(return_value=dict(authenticated=True, installed=True, installed_version=8))
        self.store = Mock()
        self.available = Mock(return_value=True)
        self.blank = Mock(return_value=True)
        self.s = owner.Flow(self.fetch, self.checker, self.store, self.available, self.blank,
                            clock=lambda: self.clock[0])

    def fetch(self, show):
        self.get_calls += 1
        show(PAGE)
        return self.rows

    def start(self, expected=""):
        pages = []
        result = self.s.start({"command":"begin","consent":True,"target":expected},pages.append)
        self.assertEqual(pages, [PAGE])
        return result

    def confirm(self, item, remember=True):
        return self.s.finish({"command":"verify","choice":item["choice"],
                              "suffix":item["suffix"],"owner":True,"remember":remember})

    def error(self, code, fn):
        with self.assertRaises(owner.Stop) as ex:
            fn()
        self.assertEqual(ex.exception.code, code)

    def test_no_network_before_explicit_consent(self):
        for msg in ({},{"command":"begin","consent":1,"target":""},{"command":"begin","consent":True,"target":"x"},
                    {"command":"begin","consent":True,"target":"","url":"http://invalid.example/"}):
            self.error("CANCELLED",lambda:self.s.start(msg,lambda _:None))
        self.assertEqual(self.get_calls,0)

    def test_no_credentials_on_the_wire(self):
        result = self.start()
        self.assertEqual(len(result),1)
        item, = result
        self.assertEqual(set(item), {"suffix","choice"})
        self.assertEqual(item["suffix"],"01AF")
        outcome = self.confirm(item)
        self.assertEqual(outcome,{"verified":True,"installed":True,"version":8,"saved":True,"target":FIRST_ID})
        public=json.dumps([result,outcome])
        for forbidden in ("PRIVATE",FIRST,"ab"*16,"0200000001af","encrypt","token","grant"):
            self.assertNotIn(forbidden,public)
        self.store.assert_called_once()
        self.assertEqual(self.store.call_args.args[0],FIRST_ID)
        self.error("CANCELLED",lambda:self.confirm(item))
        self.checker.assert_called_once()

    def join(self, item, **extra):
        return self.s.finish(dict(command="connect", choice=item["choice"],suffix=item["suffix"],
                                  owner=True,remember=True,**extra))

    def test_join_in_place_passes_user_intent_and_drops_credential(self):
        self.s.connect = Mock(return_value=dict(authenticated=True,installed=True,installed_version=8,
            link={"running":True,"state":"SENT","route":"direct","private":"do-not-forward"}))
        result = self.join(self.start(FIRST_ID)[0],observe_only=True)
        self.assertEqual(result,dict(verified=True,installed=True,saved=True,version=8,target=FIRST_ID,
                                     started=True))
        self.checker.assert_not_called()
        self.store.assert_called_once()
        self.assertEqual(self.s.connect.call_count,1)
        self.assertEqual(self.s.connect.call_args.args[-1],True)
        self.assertEqual(self.s.connect.call_args.args[2],bytes(16))
        self.assertNotIn("do-not-forward",str(result))

    def test_absent_pet_is_validated_once_without_install(self):
        self.s.connect=Mock(return_value=dict(authenticated=True,installed=False))
        r=self.join(self.start()[0])
        self.assertEqual(r,dict(verified=True,installed=False,version=None,saved=True,
                                  target=FIRST_ID,started=False))
        self.checker.assert_not_called()
        self.store.assert_called_once()
        self.assertFalse(self.s.connect.call_args.args[-1])

    def test_join_may_wait_for_release_only_before_an_attempt(self):
        self.s.connect=Mock(return_value=dict(authenticated=True,installed=False))
        self.s.occupied=Mock(side_effect=[True,False])
        picked=self.start()[0]
        self.assertEqual(self.join(picked),{"occupied":True})
        self.s.connect.assert_not_called()
        self.store.assert_not_called()
        self.assertTrue(self.join(picked)["verified"])
        self.s.connect.assert_called_once()
        self.error("CANCELLED",lambda:self.join(picked))

    def test_waiting_for_release_does_not_extend_consent(self):
        self.s.connect=Mock()
        self.s.occupied=lambda key:True
        picked=self.start()[0]
        self.assertEqual(self.join(picked),{"occupied":True})
        self.clock[0]+=121
        self.error("EXPIRED",lambda:self.join(picked))
        self.s.connect.assert_not_called()
        self.store.assert_not_called()

    def test_connect_never_uses_legacy_verify_or_false_launch(self):
        self.s.connect=Mock(return_value=dict(authenticated=True,installed=True,
                       link=dict(running=True,route="phone",state="ACK")))
        item=self.start()[0]
        self.error("VERIFY_FAILED",lambda:self.join(item))
        self.error("CANCELLED",lambda:self.join(item))
        self.store.assert_not_called()
        self.checker.assert_not_called()
        self.s.connect.assert_called_once()

    def test_verify_does_not_accept_link_flags(self):
        i=self.start()[0]
        self.error("CANCELLED",lambda:self.s.finish(dict(command="verify",choice=i["choice"],
            suffix=i["suffix"],owner=True,remember=False,observe_only=True)))
        self.checker.assert_not_called()

    def test_manual_verify_does_not_persist(self):
        item, = self.start()
        result = self.confirm(item,False)
        self.assertFalse(result["saved"])
        self.store.assert_not_called()

    def test_bound_to_selected_target_only(self):
        self.rows=[row(),row(SECOND)]
        item,=self.start(SECOND_ID)
        self.assertEqual(item["suffix"],"2B3C")
        self.assertEqual(self.confirm(item)["target"],SECOND_ID)
        self.assertEqual(self.checker.call_args.args[0],SECOND_ID)

    def test_no_default_and_two_separate_nfc_wearables(self):
        self.rows=[row(),{"deviceInfo":{"device":row(SECOND)}}]
        items=self.start()
        self.assertEqual([x["suffix"] for x in items],["01AF","2B3C"])
        self.assertNotEqual(items[0]["choice"],items[1]["choice"])
        self.assertEqual(self.confirm(items[1])["target"], SECOND_ID)

    def test_never_use_a_name_or_shared_model_number_as_a_product(self):
        self.rows=[row(model=m) for m in ("M2346B1","miwear.watch.n66cn","miwear.watch.n66tc","miwear.watch.n66nfc.extra","")]
        self.error("NO_NFC",self.start)
        self.checker.assert_not_called()

    def test_ambiguous_or_inconsistent_records_are_rejected(self):
        self.rows=[row(),row("02:00:00:01:01:AF")]
        self.error("AMBIGUOUS",self.start)

    def test_same_address_twice_is_rejected(self):
        self.rows=[row(),row()]
        self.error("AMBIGUOUS",self.start)

    def test_unsupported_products_do_not_override_details(self):
        self.device["product"]={"model":"miwear.watch.n66tc"}
        self.error("NO_NFC",self.start)

    def test_no_grant_on_redacted_mac_or_missing_permission(self):
        self.device["detail"]["mac"]="**:**:00:00:01:AF"
        self.error("NOT_GRANTED",self.start)

    def test_no_grant_on_wrong_length(self):
        self.device["detail"]["encrypt_key"]="ab"*8
        self.error("NOT_GRANTED",self.start)

    def test_no_cloud_match_for_user_selected_band(self):
        self.error("NO_MATCH", lambda:self.start(SECOND_ID))

    def test_recheck_on_occupation_without_disconnect(self):
        self.blank.side_effect=[True,False]
        item,=self.start()
        self.error("BUSY", lambda:self.confirm(item))
        self.checker.assert_not_called()
        self.store.assert_not_called()

    def test_pending_record_wins(self):
        item,=self.start()
        self.available.return_value=False
        self.error("PROTECTED",lambda:self.confirm(item))
        self.checker.assert_not_called()

    def test_timeout_cannot_be_replayed(self):
        item,=self.start()
        self.clock[0]+=121
        self.error("EXPIRED",lambda:self.confirm(item))
        self.error("CANCELLED",lambda:self.confirm(item))
        self.store.assert_not_called()

    def test_decline_clears_selection(self):
        item,=self.start()
        self.s.close()
        self.error("CANCELLED",lambda:self.confirm(item))
        self.checker.assert_not_called()

    def test_different_suffix_or_forged_session(self):
        item,=self.start()
        item["suffix"]="AAAA"
        self.error("CANCELLED",lambda:self.confirm(item))
        self.store.assert_not_called()

    def test_rejected_authentication_never_saves(self):
        self.checker.return_value=dict(authenticated=False,installed=True)
        item,=self.start()
        self.error("VERIFY_FAILED",lambda:self.confirm(item))
        self.store.assert_not_called()

    def test_failure_stays_private(self):
        self.checker.side_effect=BandError("DEVICE_BUSY")
        item,=self.start()
        self.error("BUSY",lambda:self.confirm(item))
        self.store.assert_not_called()

    def test_saving_error_does_not_turn_into_success(self):
        item,=self.start()
        self.store.side_effect=OSError("private")
        self.error("SAVE_FAILED",lambda:self.confirm(item))

    def test_named_id_conflict_no_silent_fallback(self):
        item,=self.start()
        self.assertEqual(len(item["choice"]),32)
        item["choice"]="not-the-choice"
        self.error("CANCELLED",lambda:self.confirm(item))

    def test_malformed_protocol_never_calls_network(self):
        tx=BytesIO()
        rv=owner.serve(self.s, BytesIO(b'{"consent":false,"consent":true,"command":"begin","target":""}\n'), tx)
        self.assertNotEqual(rv,0)
        self.assertEqual(self.get_calls,0)
        self.assertEqual(json.loads(tx.getvalue())["error"],"CANCELLED")

    def test_end_of_pipe_cancels_when_waiting(self):
        tx=BytesIO()
        inp=BytesIO(b'{"command":"begin","target":"","consent":true}\n')
        owner.serve(self.s,inp,tx)
        replies=[json.loads(m) for m in tx.getvalue().splitlines()]
        self.assertEqual([r.get("event") for r in replies],["page","choices","failed"])
        self.assertNotIn(b"PRIVATE",tx.getvalue())
        self.store.assert_not_called()

    def test_review_never_waits_for_verify_and_discards_grant(self):
        request = dict(command="review",target=FIRST_ID,consent=True)
        tx = BytesIO()
        # Even a second line cannot turn a review into an import.
        stream = BytesIO((json.dumps(request)+'\n{"command":"verify"}\n').encode("ascii"))
        self.assertEqual(owner.serve(self.s,stream,tx),0)
        self.assertEqual(json.loads(stream.readline()),{"command":"verify"})
        replies = [json.loads(m) for m in tx.getvalue().splitlines()]
        self.assertEqual(replies,[{"event":"page","url":PAGE},{"event":"matched","suffix":"01AF"}])
        self.assertFalse(self.s._items)
        self.assertFalse(self.s._ready)
        self.checker.assert_not_called()
        self.store.assert_not_called()

    def test_review_needs_a_single_specific_device(self):
        for target,code in (("", "CANCELLED"), (SECOND_ID,"NO_MATCH")):
            request = dict(command="review",target=target,consent=True)
            tx = BytesIO()
            stream = BytesIO((json.dumps(request)+'\n').encode("ascii"))
            once = owner.Flow(self.fetch,self.checker,self.store,self.available,self.blank)
            self.assertEqual(owner.serve(once,stream,tx),2)
            self.assertEqual(json.loads(tx.getvalue().splitlines()[-1])["error"],code)
        self.assertEqual(self.get_calls,1)
        self.checker.assert_not_called()
        self.store.assert_not_called()

    def test_bad_redirect_does_not_reach_native_window(self):
        def wrong(show):
            show("https://account.xiaomi.com.example.org")
            return [row()]
        self.s.fetch=wrong
        pages=[]
        self.error("PAGE_REFUSED",lambda:self.s.start(dict(command="begin",target="",consent=True),pages.append))
        self.assertEqual(pages,[])

    def test_vendor_login_cluster_must_be_exact_and_https(self):
        page = "https://c3.account.xiaomi.com/longPolling/login?synthetic=1"
        self.assertTrue(owner.login_origin(page))
        for bad in ("c3.account.xiaomi.com.attacker.invalid", "c3.account.xiaomi.com:443",
                    "www.mi.com","thirdparty.account.xiaomi.com","c3.lp.account.xiaomi.com"):
            self.assertFalse(owner.login_origin(page.replace("c3.account.xiaomi.com",bad)))
        for bad in ("http://c3.account.xiaomi.com/longPolling/login",
                    "https://c3.account.xiaomi.com/other",
                    "https://c3.account.xiaomi.com/longPolling/login/../other"):
            self.assertFalse(owner.login_origin(bad))


if __name__ == "__main__":
    unittest.main()

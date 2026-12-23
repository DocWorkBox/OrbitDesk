"""Regression coverage for the shipping payload allowlist. No device access."""
import unittest
from OrbitDesk.qa import payload


class ReleaseContents(unittest.TestCase):
    def test_private_band_receipts_never_ship_even_if_removed_from_their_folder(self):
        for file in ("bad.PENDING", "nested/test.pending", "staged.gRaNt", "BandGrants/file.unknown"):
            with self.assertRaises(ValueError):
                payload.check_files(set(payload.EXECUTABLES) | {file})

    def test_source_guides_cannot_publish_broken_gallery_links(self):
        docs={"faces/README.md":"[演示](画廊.html) ![状态](design-sheet.png) [帮助](../README.md)",
              "README.md":"[官方网站](https://example.com/) [内部](#说明)"}
        files=set(docs)|{"faces/画廊.html","faces/design-sheet.png"}
        payload.check_guides(docs,files)
        for omit in ("faces/画廊.html","faces/design-sheet.png","README.md"):
            with self.assertRaises(ValueError):payload.check_guides(docs,files-{omit})
        with self.assertRaises(ValueError):
            payload.check_guides({"README.md":"[文档](../elsewhere.md)"},files)
        for text in ("绑定 Mimi","你好，咪咪","返回 Mimi 列表","启动 miMi 记载"):
            with self.assertRaises(ValueError):
                payload.check_guides({"README.md":text},files)

    def test_user_facing_copy_uses_dot_and_dots_without_personal_defaults(self):
        good={"ui/index.html":"绑定 Dot · Dot 通话 · 可与 Dot 昵称不同",
              "ui/app.js":"检查 Dot 绑定 · Dot 通话",
              "BindingHeader.cs":"绑定 Dot · 返回 Dots · Dot 昵称",
              "MainActivity.java":"星眸互联"}
        payload.check_copy(good)
        for key in good:
            for bad in ("绑定 Mimi","MIMI","小咪","你好，咪咪","桌搭 8352","呼叫米米","ｍｉｍｉ"):
                with self.subTest(source=key,bad=bad),self.assertRaises(ValueError):
                    payload.check_copy({**good,key:good[key]+" "+bad})
        for key,old,new in (("BindingHeader.cs","返回 Dots","返回 Dot"),("ui/index.html","绑定 Dot","绑定 Dots"),
                            ("ui/app.js","Dot 通话","Dots 通话")):
            with self.assertRaises(ValueError):
                payload.check_copy({**good,key:good[key].replace(old,new)})
        for text in ("手环 v8","连接星眸桌宠","使用当前 Dot","匹配你设的昵称"):
            payload.check_copy({"MainActivity.java":text})

    def test_old_named_helpers_are_not_interchangeable_with_current_ones(self):
        for host,required in (("DotSetup","返回 Dots"),("DotSetup","绑定 Dot"),("DotVoice","挂断当前 Dot 通话"),("DotVoice","RELEASED"),("DotVoice","CAPTURE_STATE"),("DotVoice","PARKED"),("DotVoice","LOCAL_HOLD"),("DotVoice","LOCAL_RESUME"),("DotVoice","HandBack")):
            name="webdot/"+host+".exe"
            keys=set(payload.MUST[name])
            self.assertIn(required,keys)
            for enc in ("utf8","utf-16-le"):
                blob=b"____".join(k.encode(enc) for k in keys-{required})
                with self.assertRaises(ValueError):payload.check_helper(name,blob)
                payload.check_helper(name,blob+b"____"+required.encode(enc))

    def test_windows_runtime_and_notices_must_travel_together(self):
        from pathlib import Path
        voice=Path(__file__).resolve().parents[1]/"voice"/"notices"
        values={"notices/"+f.name:f.read_bytes() for f in voice.glob("*.txt")}
        self.assertEqual(len(values),2)
        for key in values:
            self.assertIn(b"Microsoft",values[key])
        runtime=payload.ORT_DLL
        self.assertTrue(runtime.endswith("onnxruntime.dll"))
        digests={key:payload.ort_hash(key,v) for key,v in values.items()}
        digests[runtime]=payload.ORT_HASHES[runtime]
        payload.check_ort(digests)
        for key in digests:
            with self.assertRaises(ValueError):payload.check_ort({**digests,key:"bad"})
            with self.assertRaises(ValueError):payload.check_ort({k:v for k,v in digests.items() if k!=key})
        for key,content in values.items():
            self.assertEqual(payload.ort_hash(key,content.replace(b"\n",b"\r\n")),digests[key])
        self.assertNotEqual(payload.ort_hash(runtime,b"a\r\n"),payload.ort_hash(runtime,b"a\n"))

    def test_must_contain_the_whole_voice_runtime(self):
        base=set(payload.VOICE)|{'OrbitDesk.dock_history','OrbitDesk.winlog'}
        self.assertTrue(base)
        self.assertEqual(payload.check_modules(base),len(base))
        for name in base:
            with self.assertRaises(ValueError):payload.check_modules(base-{name})
        for name in ("mimi_local","mimi_test","ptt","ptt.legacy","astrobox","orbit.astrobox.stub","work.ptt"):
            with self.assertRaises(ValueError):payload.check_modules(base|{name})

    def test_no_fallback_engines_in_helpers(self):
        for name,old in (("DockWakeInput.exe","IAudioRenderClient"),("DockWakeInput.exe","System.Speech"),
                         ("DockKeys.exe","--check-pair"),("DotCallActivity.exe","--routes"),
                         ("DockKeys.exe","TryPauseAsync")):
            data=b"__".join(x.encode() for x in payload.MUST[name])
            payload.check_helper(name,data)
            for enc in ("utf8","utf-16-le"):
                with self.assertRaises(ValueError):payload.check_helper(name,data+old.encode(enc))
            with self.assertRaises(ValueError):payload.check_helper(name,b"")

    def test_wake_helper_supports_read_only_preflight(self):
        name="DockWakeInput.exe"
        old=b"--wake-frames__IInputFrames__DockTarget"
        with self.assertRaises(ValueError):payload.check_helper(name,old)
        self.assertTrue({"DockAccess","--check-access","CheckAccess","GetDefaultAsync"}<=set(payload.MUST[name]))
        payload.check_helper(name,b"__".join(x.encode() for x in payload.MUST[name]))

    def test_deployment_must_contain_both_meter_and_arrival_checks(self):
        old=b"--watch__--wake-pid__DockTarget"
        with self.assertRaises(ValueError):
            payload.check_helper("DotCallActivity.exe",old)
        old+=b"__--await-dock__RegisterEndpointNotificationCallback__DockArrival"
        with self.assertRaises(ValueError):payload.check_helper("DotCallActivity.exe",old)
        payload.check_helper("DotCallActivity.exe",old+b"__ports_verified")

    def test_does_not_accept_an_extra_executable(self):
        base=set(payload.EXECUTABLES)
        payload.check_files(base)
        for extra in ("notices/other.exe","engine/standby-state/status.json","engine/_internal/kws-model/mimi.txt",
                      "engine/_internal/webdot/record.wav","engine/choice.v3","session.json","keys.pfx","user.PCM"):
            with self.assertRaises(ValueError):payload.check_files(base|{extra})
        for remove in base:
            with self.assertRaises(ValueError):payload.check_files(base-{remove})

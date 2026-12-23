import json
import unittest
from unittest.mock import patch
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from OrbitDesk.test_delta import Packages, digest


class SignedFeedTests(Packages):
    def setUp(self):
        super().setUp()
        self.signer = Ed25519PrivateKey.generate()
        self.pin = self.signer.public_key().public_bytes_raw().hex()

    def test_signed_feed_has_only_exact_origin_filename_and_unique_sources(self):
        feed = self.need("update_feed")
        publisher = self.need("publish_update")
        assets = publisher.bundle("1.7.0",self.new,{"1.5.2":self.old},self.signer)
        self.assertEqual(set(assets),{"OrbitDesk-1.7.0-update.json","OrbitDesk-1.5.2-to-1.7.0-win64.odp"})
        blob = assets["OrbitDesk-1.7.0-update.json"]
        with patch.object(feed,'PUBLIC_KEY',self.pin):
            doc = feed.verify(blob,"1.7.0","1.5.2")
            self.assertEqual(doc["manifest"],self.target)
            self.assertEqual(doc["zip"]["sha256"],digest(self.new))
            self.assertEqual(doc["deltas"][0]["base"], self.origin)
            self.assertEqual(doc["deltas"][0]["size"],len(assets[doc["deltas"][0]["name"]]))
            for v,cur in [("1.6.0","1.5.2"),("1.7.0","1.7.0"),("1.7.0","1.7.1")]:
                with self.assertRaises(feed.Untrusted): feed.verify(blob,v,cur)
            for wrong in (blob.replace(b'1.7.0',b'1.8.0'),blob[:-7],b'{}',b'null',b'X'*65537):
                with self.assertRaises(feed.Untrusted): feed.verify(wrong,"1.7.0","1.5.2")
        with patch.object(feed,'PUBLIC_KEY','01'*32), self.assertRaises(feed.Untrusted):
            feed.verify(blob,"1.7.0","1.5.2")

    def test_even_signed_content_cannot_choose_remote_or_local_paths(self):
        feed = self.need("update_feed")
        publisher = self.need("publish_update")
        with patch.object(feed,'PUBLIC_KEY',self.pin):
            assets = publisher.bundle("1.7.0",self.new,{"1.5.2":self.old},self.signer)
            doc = feed.verify(assets["OrbitDesk-1.7.0-update.json"],"1.7.0","1.5.2")
            for value in [dict(doc,repo='someone/else'),dict(doc,platform='linux'),
                          dict(doc,zip=dict(doc["zip"],size=True)),dict(doc,extra='https://example.org/'),
                          dict(doc,zip=dict(doc["zip"],name='../outside.zip')),
                          dict(doc,deltas=doc["deltas"]*2),dict(doc,deltas=[dict(doc["deltas"][0],name='other.odp')])]:
                with self.assertRaises(feed.Untrusted):
                    feed.verify(publisher.signed(value,self.signer),"1.7.0","1.5.2")

    def test_publisher_omits_inefficient_and_identical_patches(self):
        publisher = self.need("publish_update")
        for old in (self.new,):
            files = publisher.bundle("1.7.0",self.new,{"1.5.2":old},self.signer)
            self.assertEqual(list(files),["OrbitDesk-1.7.0-update.json"])
        with self.assertRaises(ValueError):
            publisher.bundle("1.7.0",self.new,{"1.7.0":self.old},self.signer)

    @unittest.skipUnless(__import__("os").name=="nt","Windows data protection")
    def test_local_publisher_key_is_not_replaced(self):
        publisher = self.need("publish_update")
        path = self.base/'publisher-key'
        key = publisher.identity(path,create=True)
        self.assertNotIn(key.private_bytes_raw(),path.read_bytes())
        self.assertEqual(publisher.identity(path).public_key().public_bytes_raw(),
                         key.public_key().public_bytes_raw())
        with self.assertRaises(FileExistsError):
            publisher.identity(path,create=True)
        self.assertNotIn(key.private_bytes_raw(),path.read_bytes())

if __name__ == '__main__':
    unittest.main()

"""Release labels are independent of upgrade ordering and wire protocol."""
from pathlib import Path
import json
import unittest
from zipfile import ZipFile
from OrbitDesk import VERSION, band


class ReleaseLabel(unittest.TestCase):
    def test_release_one(self):
        self.assertEqual(VERSION, '1.0.0')
        self.assertEqual(band.VERSION,19)
        self.assertIn((10,19),band.DISPLAY_BUILDS)
        self.assertIn((10,16),band.DISPLAY_BUILDS)
        self.assertIn((10,17),band.DISPLAY_BUILDS)
        self.assertEqual(band.BUNDLE.name,'OrbitPet-V1.rpk')
        self.assertEqual(band.dry_run()['release'],'V1.0.2')
        with ZipFile(band.BUNDLE) as z:
            for file in ('manifest.json','manifest-watch.json'):
                values=json.loads(z.read(file))
                self.assertEqual(values['versionCode'],band.VERSION)
                self.assertEqual(values['versionName'],'1.0.2')
                self.assertEqual(values['package'],band.PACKAGE)

    def test_supported_preview_still_upgrades_without_losing_art(self):
        previous=Path(band.__file__).parent/'assets/orbitpet-v16.rpk'
        with ZipFile(previous) as before,ZipFile(band.BUNDLE) as current:
            old=json.loads(before.read('manifest.json'))
            new=json.loads(current.read('manifest.json'))
            self.assertEqual(old['package'],new['package'])
            self.assertLess(old['versionCode'],new['versionCode'])
            images=[p for p in before.namelist() if p.startswith(('common/frames/','common/theme')) and p.endswith('.png')]
            self.assertEqual(len(images),384)
            self.assertEqual(set(images),{p for p in current.namelist() if p.startswith(('common/frames/','common/theme')) and p.endswith('.png')})
            for path in images:self.assertEqual(current.read(path),before.read(path))

import os
import shutil
import sys
import tempfile
import unittest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(ROOT, "tools"))

try:
    from PIL import Image
    from shrink_images import shrink
except ImportError:  # pragma: no cover
    Image = None
    shrink = None


@unittest.skipIf(Image is None, "Pillow is not installed")
class ShrinkImagesTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="obs-clicker-shrink-")
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def test_shrink_applies_exif_orientation_and_keeps_backup(self):
        source = os.path.join(self.tmp, "photo.jpg")
        image = Image.new("RGB", (6000, 4000), (120, 30, 30))
        exif = Image.Exif()
        exif[0x0112] = 6  # rotate 90 degrees
        image.save(source, "JPEG", quality=90, exif=exif)

        old, new, backup = shrink(
            source, os.path.join(self.tmp, "backup"), max_side=1000, quality=90)

        self.assertEqual((6000, 4000), old)
        self.assertEqual(1000, new[1])
        self.assertTrue(660 <= new[0] <= 670)
        self.assertTrue(os.path.isfile(backup))
        with Image.open(backup) as original:
            self.assertEqual((6000, 4000), original.size)
        with Image.open(source) as result:
            self.assertEqual(1000, result.size[1])


if __name__ == "__main__":
    unittest.main()

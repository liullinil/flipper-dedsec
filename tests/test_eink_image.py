import unittest

from PIL import Image

from tools.eink_image import PROFILES, convert


class InkConversionTest(unittest.TestCase):
    def test_all_profiles_match_their_framebuffer(self):
        for profile, (vendor, name, width, height) in PROFILES.items():
            with self.subTest(profile=profile):
                image = Image.new("1", (width, height), 1)
                image.putpixel((0, height - 1), 0)
                fields = dict(line.split(": ", 1) for line in convert(image, profile).splitlines())
                stride = (height + 7) // 8
                self.assertEqual(fields["Manufacturer type"], str(vendor))
                self.assertEqual(fields["Screen name"], name)
                self.assertEqual(fields["Data total"], str(width * stride))
                rows = [bytes.fromhex(fields[f"Block {x}"]) for x in range(width)]
                self.assertTrue(all(len(row) == stride for row in rows))
                self.assertEqual(rows[0][0], 0x7F)
                self.assertEqual(rows[-1][0], 0xFF)

    def test_transparent_input_uses_white_background(self):
        fields = convert(Image.new("RGBA", (2, 2), (0, 0, 0, 0)), "ws290")
        self.assertIn("Block 0: " + " ".join(["FF"] * 16), fields)

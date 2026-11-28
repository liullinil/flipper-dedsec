import hashlib
import json
from pathlib import Path
import unittest

from tools.region_catalog import CC1101_BANDS, compile_catalog, load_labels, physical_bands


DATA = Path(__file__).resolve().parents[1] / "firmware/region"


class RegionCatalogTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.bundle = json.loads((DATA / "bundle.json").read_bytes())
        cls.labels = load_labels(DATA / "country_names.tsv")

    def test_pinned_input_and_reproducible_firmware_table(self):
        self.assertEqual(hashlib.sha256((DATA / "bundle.json").read_bytes()).hexdigest(),
                         "c2df93521086df95f1fc070c06947f2bd22d5a080f3325c491ef566e94e0a0ba")
        self.assertEqual(len(self.bundle["countries"]), 131)
        self.assertEqual(len(self.bundle["bands"]), 31)
        self.assertEqual(compile_catalog(self.bundle, self.labels),
                         (DATA / "profile_catalog.inc").read_text(encoding="ascii"))

    def test_frequency_limits_and_source_metadata(self):
        profiles = self.bundle["countries"]
        self.assertEqual(physical_bands(self.bundle, profiles["CY"]),
                         [(433_050_000, 434_790_000, 12, 50), (868_150_000, 868_550_000, 12, 50)])
        self.assertEqual(physical_bands(self.bundle, profiles["US"]),
                         [(304_100_000, 321_950_000, 12, 50), (433_050_000, 434_790_000, 12, 50),
                          (915_000_000, 928_000_000, 12, 50)])
        self.assertEqual(physical_bands(self.bundle, profiles["AE"]), [(420_000_000, 440_000_000, -6, 50)])
        self.assertEqual(physical_bands(self.bundle, profiles["IN"]), [(433_050_000, 434_790_000, 10, 10)])
        self.assertEqual(physical_bands(self.bundle, self.bundle["default"]),
                         [(312_000_000, 315_250_000, 12, 50), (920_500_000, 923_500_000, 12, 50)])

    def test_every_country_matches_original_inside_hardware_limits(self):
        bands = self.bundle["bands"]
        endpoints = {value for band in bands.values() for value in (band["start"], band["end"])}
        endpoints.update(value for hw in CC1101_BANDS for value in hw)
        edge_hz = {hz + delta for hz in endpoints for delta in (-1, 0, 1)}
        for country, keys in [*self.bundle["countries"].items(), ("WW", self.bundle["default"])]:
            compiled = physical_bands(self.bundle, keys)
            for hz in edge_hz:
                expected = [(bands[k]["max_power"], bands[k]["duty_cycle"]) for k in keys
                            if bands[k]["start"] <= hz <= bands[k]["end"] and
                            any(start <= hz <= end for start, end in CC1101_BANDS)]
                actual = [(power, duty) for start, end, power, duty in compiled if start <= hz <= end]
                self.assertEqual(actual, expected, (country, hz))

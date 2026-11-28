from collections import Counter
from pathlib import Path
import unittest

from tools.amiibo_catalog import build_catalog


CATALOG_DIR = Path(__file__).resolve().parents[1] / "firmware" / "amiibo"


class AmiiboCatalogTest(unittest.TestCase):
    def test_snapshot_search_and_cross_references(self):
        catalog = (CATALOG_DIR / "catalog.tsv").read_bytes().decode("ascii")
        games = (CATALOG_DIR / "games.tsv").read_bytes().decode("ascii").splitlines()
        rows = [line.split("\t") for line in catalog.splitlines()]
        self.assertNotIn("\r", catalog)
        self.assertEqual(len(set(row[0] for row in rows)), 954)
        self.assertEqual(Counter(row[4] for row in rows),
                         {"Figure": 260, "Card": 674, "Yarn": 5, "Band": 9, "Block": 6})
        self.assertEqual(games, sorted(set(games), key=str.casefold))
        self.assertEqual(len(games), 131)
        self.assertEqual(rows, sorted(rows, key=lambda row: (row[1].casefold(), row[2].casefold(), row[0])))
        total = 0
        for model, name, amiibo_series, game_series, kind, indices in rows:
            self.assertRegex(model, r"^[0-9a-f]{16}$")
            self.assertTrue(all((name, amiibo_series, game_series, kind)))
            references = [int(token) for token in indices.split(",")] if indices else []
            self.assertEqual(references, sorted(set(references)))
            self.assertTrue(all(1 <= ref <= len(games) for ref in references))
            total += len(references)
        self.assertEqual(total, 9301)
        smash_mario = next(row for row in rows if row[1:3] == ["Mario", "Super Smash Bros."])
        titles = [games[int(i) - 1] for i in smash_mario[5].split(",")]
        self.assertIn("Super Smash Bros. Ultimate", titles)
        self.assertTrue(any(row[1] == "Noir Dedede (& Hydra)" for row in rows))

    def test_import_disambiguates_models_and_merges_multiplatform_titles(self):
        first, second = "0x012000010000aa02", "0x012000000001aa02"
        models = {"amiibos": {first: {"name": "Renée"}, second: {"name": "Renée"}},
                  "amiibo_series": {"0xaa": "Test Series"}, "game_series": {"0x012": "Test Game"},
                  "types": {"0x01": "Card", "0x00": "Figure"}}
        game = {"gameName": "Renée’s Adventure"}
        platforms = {"gamesSwitch": [game], "gamesSwitch2": [game], "gamesWiiU": [], "games3DS": []}
        empty = {platform: [] for platform in platforms}
        compatibility = {"amiibos": {first: platforms, second: empty}}
        files = build_catalog(models, compatibility)
        self.assertEqual(files["games.tsv"], b"Renee's Adventure\n")
        lines = files["catalog.tsv"].decode().splitlines()
        self.assertEqual(lines[0], "012000000001aa02\tRenee\tTest Series\tTest Game\tFigure\t")
        self.assertEqual(lines[1], "012000010000aa02\tRenee\tTest Series\tTest Game\tCard\t1")
        del compatibility["amiibos"][first]
        with self.assertRaisesRegex(ValueError, "Model IDs differ"):
            build_catalog(models, compatibility)

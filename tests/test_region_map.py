import unittest
from unittest.mock import patch

from fastapi import Request

from github_data import SNAPSHOT, SUPPLEMENT
from main import heatmap, home
from region_map import TILES, map_context, map_records
from regions import REGIONS


class RegionMapTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.base = SNAPSHOT.read_text(encoding="utf-8")
        cls.supplement = SUPPLEMENT.read_text(encoding="utf-8")
        cls.records = map_records(cls.base, cls.supplement)

    def test_tiles_cover_known_regions_without_repeating_coordinates(self):
        self.assertEqual(len(TILES), 89)
        self.assertEqual(len({(tile.row, tile.column) for tile in TILES}), len(TILES))
        self.assertEqual(len({tile.region for tile in TILES}), len(TILES))
        self.assertLessEqual(set(REGIONS), {tile.region for tile in TILES} | {tile.source for tile in TILES})

    def test_compact_layout_has_no_horizontal_gaps_below_the_northern_edge(self):
        rows = {}
        for tile in TILES:
            rows.setdefault(tile.row, set()).add(tile.column)
        for row, columns in sorted(rows.items())[1:]:
            with self.subTest(row=row):
                self.assertEqual(columns, set(range(min(columns), max(columns) + 1)))
                self.assertTrue(columns & rows[row - 1])

    def test_home_page_has_a_map_button_with_a_tile_icon(self):
        request = Request({"type": "http", "method": "GET", "path": "/", "headers": []})
        page = home(request).body.decode("utf-8")
        self.assertIn('class="map-nav-link" href="/map"', page)
        self.assertIn('class="map-nav-icon" aria-hidden="true"', page)

    def test_rank_change_and_missing_values_match_the_selected_year(self):
        result = map_context(self.records, "federal_transfer_share", 2023)
        chelyabinsk = next(row for row in result["tiles"] if row["tile"].label == "ЧЕЛ")
        self.assertEqual(result["count"], 85)
        self.assertEqual(chelyabinsk["value"], "12,51 %")
        self.assertEqual(chelyabinsk["change"], "-4,74 п. п.")
        self.assertEqual(chelyabinsk["rank"], "70 из 85")
        unavailable = map_context(self.records, "federal_transfer_share", 2019)
        self.assertEqual(unavailable["count"], 0)
        self.assertEqual(unavailable["legend"], [])
        self.assertTrue(all(not row["available"] for row in unavailable["tiles"]))

    def test_map_page_renders_selected_metric_and_area(self):
        request = Request({"type": "http", "method": "GET", "path": "/map", "headers": []})
        with patch("main.github_dataset", return_value=(self.base, "github-snapshot")), patch(
            "main.supplementary_dataset", return_value=(self.supplement, "snapshot")
        ):
            result = heatmap(request, "grp_structure_c", 2023, "Тюменская область")
        page = result.body.decode("utf-8")
        self.assertEqual(page.count('data-passport-region='), 89)
        self.assertIn('value="grp_structure_c" selected', page)
        self.assertIn('<h3 id="map-region-name">Тюменская область</h3>', page)
        self.assertIn('>Тюменская область без автономных округов</p>', page)

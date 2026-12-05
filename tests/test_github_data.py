import unittest
from io import BytesIO
from unittest.mock import patch

from fastapi import UploadFile

from github_data import SNAPSHOT, SUPPLEMENT, Sheet, add_supplement, github_dataset, sheet_records
from indicators import STRUCTURE_SECTORS
from main import dataset_info, passport
from web_result import passport_context


class GitHubDataTests(unittest.TestCase):
    def test_extracts_years_and_corrects_region_names_in_retail_sheet(self):
        rows = iter([
            ("Оборот розницы, млн руб.",),
            (None, 2019, 2020, 2021, 2022, 2023),
            ("Ямало-Ненецкий автономный округ – Югра", 1, 2, 3, "…", 5),
            ("Уральский федеральный округ", 10, 20, 30, 40, 50),
        ])
        records = list(sheet_records(rows, Sheet("15.1.", "retail_turnover_rub", factor=1_000_000)))
        self.assertEqual(len(records), 4)
        self.assertEqual(records[-1], ("Ямало-Ненецкий автономный округ", 2023, "retail_turnover_rub", 5_000_000))

    def test_github_failure_returns_the_offline_copy(self):
        with patch("github_data.download_github_csv", side_effect=TimeoutError):
            csv_text, mode = github_dataset()
        self.assertEqual(mode, "github-snapshot")
        self.assertEqual(csv_text.encode("utf-8"), SNAPSHOT.read_bytes())

    def test_selected_year_keeps_rank_and_change_from_the_full_dataset(self):
        source = SNAPSHOT.read_bytes()
        region = "Челябинская область"
        with BytesIO(source) as stream:
            dataset = dataset_info(UploadFile(stream, filename="github.csv"), include_years=True)
        self.assertEqual(dataset["error_count"], 0)
        self.assertEqual(len(dataset["regions"]), 87)
        self.assertEqual(dataset["years"][region], [2023, 2022, 2021, 2020, 2019])

        with BytesIO(source) as stream:
            report = passport(UploadFile(stream, filename="github.csv"), region, year=2023)
        indicators = {row["indicator"]: row for row in report["indicators"]}
        self.assertEqual(len(indicators), 14)
        self.assertEqual({row["year"] for row in report["indicators"]}, {2023})
        self.assertEqual(indicators["retail_turnover_rub"]["rank"], 12)
        self.assertEqual(indicators["retail_turnover_rub"]["compared_regions"], 85)
        self.assertAlmostEqual(indicators["retail_turnover_rub"]["per_capita"], 262_781.86, places=2)
        self.assertAlmostEqual(indicators["unemployment"]["change_value"], -0.7)
        self.assertEqual(indicators["unemployment"]["change_unit"], "п. п.")
        self.assertIsNone(indicators["unemployment"]["per_capita"])
        self.assertAlmostEqual(indicators["budget_balance_rub"]["value"], 7_506_646_038.67)

    def test_supplement_uses_the_matching_budget_and_its_own_year(self):
        source = add_supplement(SNAPSHOT.read_text(), SUPPLEMENT.read_text()).encode()
        with BytesIO(source) as stream:
            dataset = dataset_info(UploadFile(stream, filename="github.csv"))
        self.assertEqual(dataset["error_count"], 0)
        self.assertEqual(dataset["record_count"], 16620)

        with BytesIO(source) as stream:
            result = passport(UploadFile(stream, filename="github.csv"), "Челябинская область", year=2023)
        rows = {row["indicator"]: row for row in result["indicators"]}
        self.assertEqual(rows["tax_nontax_rub"]["value"], 239_024_585_410)
        self.assertEqual(rows["state_debt_rub"]["value"], 52_690_000_000)
        self.assertAlmostEqual(rows["debt_load"]["value"], 22.04)
        self.assertAlmostEqual(rows["federal_transfer_share"]["value"], 12.51)
        self.assertAlmostEqual(rows["federal_transfer_share"]["change_value"], -4.74)
        self.assertEqual(rows["sme_count"]["value"], 140_826)
        self.assertEqual(set(rows) & STRUCTURE_SECTORS.keys(), STRUCTURE_SECTORS.keys())
        self.assertEqual(rows["grp_structure_c"]["value"], 35.9)
        self.assertAlmostEqual(rows["grp_structure_c"]["change_value"], 1.9)
        context = passport_context(result)
        self.assertEqual(context["summary"], "2023 · Показателей — 20")
        self.assertEqual(len(context["structure"][2023]), 20)

        with BytesIO(source) as stream:
            result = passport(UploadFile(stream, filename="github.csv"), "Челябинская область", year=2021)
        self.assertNotIn("federal_transfer_share", {row["indicator"] for row in result["indicators"]})

import csv
import unittest
from contextlib import closing
from io import BytesIO, StringIO
from pathlib import Path

from openpyxl import Workbook

from cleaning import Record, TableHeaderError, clean_table
from passport import build_passport
from table_reader import iter_csv_rows, iter_xlsx_rows
from web_result import make_passport_csv


DATA_DIR = Path(__file__).resolve().parents[1] / "data"
KURGAN = "Курганская область"
SVERDLOVSK = "Свердловская область"
CHELYABINSK = "Челябинская область"
TURNOVER = "retail_turnover_rub"


def record(region: str, year: int, indicator: str, value: float) -> Record:
    return {"region": region, "year": year, "indicator": indicator, "value": value}


class ImportTests(unittest.TestCase):
    def test_import_examples_in_both_layouts_and_file_formats(self):
        expected = None
        for name in ("example_rosstat.csv", "example_rosstat_wide.csv"):
            path = DATA_DIR / name
            with path.open("rb") as file, closing(iter_csv_rows(file)) as rows:
                csv_result = clean_table(rows)

            # В XLSX годы и значения записываем числами, как в статистической таблице.
            with BytesIO() as file, closing(Workbook()) as workbook:
                with path.open(encoding="utf-8-sig", newline="") as source:
                    for row in csv.reader(source, delimiter=";"):
                        workbook.active.append([int(cell) if cell.isdecimal() else cell for cell in row])
                workbook.save(file)
                file.seek(0)
                with closing(iter_xlsx_rows(file)) as rows:
                    xlsx_result = clean_table(rows)

            for file_format, result in (("CSV", csv_result), ("XLSX", xlsx_result)):
                with self.subTest(example=name, file_format=file_format):
                    self.assertEqual(result["errors"], [])
                    self.assertEqual(len(result["records"]), 18)
                    if expected is None:
                        expected = result["records"]
                    self.assertCountEqual(result["records"], expected)

    def test_wide_keeps_valid_years_and_reports_original_rows(self):
        result = clean_table(iter([
            ["Регион", "Показатель", 2021, 2022, 2023, 2024],
            ["Свердловская обл.", "population", "100", "нет данных", "150", None],
            [],
            [SVERDLOVSK, "population", 999, 125, 160, 175],
        ]), header_row=4)

        self.assertCountEqual(result["records"], [
            record(SVERDLOVSK, 2021, "population", 100),
            record(SVERDLOVSK, 2022, "population", 125),
            record(SVERDLOVSK, 2023, "population", 150),
            record(SVERDLOVSK, 2024, "population", 175),
        ])
        self.assertEqual({error["row"] for error in result["errors"]}, {5, 7})
        for row, years in ((5, (2022, 2024)), (7, (2021, 2023))):
            reasons = [reason for error in result["errors"] if error["row"] == row for reason in error["reasons"]]
            for year in years:
                with self.subTest(row=row, year=year):
                    year_reasons = [reason for reason in reasons if str(year) in reason]
                    self.assertTrue(year_reasons)
                    if row == 7:
                        self.assertTrue(any("строк" in reason and "5" in reason for reason in year_reasons))

    def test_selected_header_skips_preamble_in_both_file_formats(self):
        source = [
            ["Оборот розницы, руб.\nРосстат"],
            [],
            ["Регион", "Показатель", 2022, 2023],
            [SVERDLOVSK, TURNOVER, "120,5", "—"],
        ]
        csv_text = StringIO()
        csv.writer(csv_text, delimiter=";").writerows(source)
        with BytesIO(csv_text.getvalue().encode("cp1251")) as file:
            with closing(iter_csv_rows(file, header_row=3)) as rows:
                from_csv = clean_table(rows, header_row=3)

        with BytesIO() as file, closing(Workbook()) as workbook:
            for row in source:
                workbook.active.append(row)
            workbook.save(file)
            file.seek(0)
            with closing(iter_xlsx_rows(file, header_row=3)) as rows:
                from_xlsx = clean_table(rows, header_row=3)

        self.assertEqual(from_csv, from_xlsx)
        self.assertEqual(from_csv["records"], [record(SVERDLOVSK, 2022, TURNOVER, 120.5)])
        self.assertEqual(from_csv["errors"][0]["row"], 4)
        self.assertIn("2023", from_csv["errors"][0]["reasons"][0])

    def test_import_rejects_incomplete_and_duplicate_headers(self):
        for header in (
            ["region", "year", "indicator", "indicator"],
            ["Код", "Показатель", 2022],
            ["Регион", "Показатель", "2022", 2022],
            ["Регион", "Показатель", "период"],
        ):
            with self.subTest(header=header):
                with self.assertRaises(TableHeaderError):
                    clean_table(iter([header]))


class PassportTests(unittest.TestCase):
    def test_csv_export_preserves_text_as_text(self):
        result = {
            "region": CHELYABINSK,
            "indicators": [{
                "indicator": '=1+1; "пример"',
                "year": 2024,
                "value": 12.5,
                "change_percent": None,
                "rank": 1,
                "compared_regions": 1,
                "per_capita": None,
            }],
        }
        csv_text = make_passport_csv(result)
        self.assertTrue(csv_text.startswith("\ufeff"))
        row, = csv.DictReader(StringIO(csv_text.lstrip("\ufeff")), delimiter=";")
        self.assertEqual(row["Показатель"], "'=1+1; \"пример\"")
        self.assertEqual(row["Значение"], "12,5")
        self.assertEqual(row["На душу населения"], "")

    def test_change_uses_previous_calendar_year_and_per_capita_uses_same_region(self):
        records = [
            record(KURGAN, 2021, TURNOVER, 100),
            record(KURGAN, 2023, TURNOVER, 120),
            record(KURGAN, 2024, TURNOVER, 150),
            record(KURGAN, 2025, TURNOVER, 0),
            record(KURGAN, 2026, TURNOVER, 50),
            record(KURGAN, 2023, "population", 10),
            record(KURGAN, 2024, "population", 0),
            record(KURGAN, 2026, "population", 5),
            record(SVERDLOVSK, 2021, "population", 2),
        ]
        passport = build_passport(records, KURGAN)
        turnover = [row for row in passport if row["indicator"] == TURNOVER]

        self.assertEqual([row["year"] for row in turnover], [2021, 2023, 2024, 2025, 2026])
        self.assertEqual([row["change_percent"] for row in turnover], [None, None, 25, -100, None])
        self.assertEqual([row["per_capita"] for row in turnover], [None, 12, None, None, 10])
        for row in passport:
            if row["indicator"] == "population":
                self.assertIsNone(row["per_capita"])

    def test_rank_compares_same_year_and_indicator_and_keeps_ties(self):
        records = [
            record(KURGAN, 2023, TURNOVER, 100),
            record(SVERDLOVSK, 2023, TURNOVER, 100),
            record(CHELYABINSK, 2023, TURNOVER, 50),
            record(KURGAN, 2022, TURNOVER, 300),
            record(CHELYABINSK, 2023, "population", 200),
        ]
        for region, expected_rank in ((KURGAN, 1), (SVERDLOVSK, 1), (CHELYABINSK, 3)):
            with self.subTest(region=region):
                row = next(row for row in build_passport(records, region)
                           if row["indicator"] == TURNOVER and row["year"] == 2023)
                self.assertEqual((row["rank"], row["compared_regions"]), (expected_rank, 3))

    def test_rank_excludes_overlapping_oblast_total_only_if_component_is_available(self):
        for oblast, component in (
            ("Тюменская область", "Ямало-Ненецкий автономный округ"),
            ("Архангельская область", "Ненецкий автономный округ"),
        ):
            with self.subTest(oblast=oblast):
                records = [
                    record(oblast, 2022, TURNOVER, 1000),
                    record(oblast, 2023, TURNOVER, 1000),
                    record(component, 2023, TURNOVER, 200),
                    record(KURGAN, 2022, TURNOVER, 100),
                    record(KURGAN, 2023, TURNOVER, 100),
                ]
                before, after = build_passport(records, oblast)
                self.assertEqual((before["rank"], before["compared_regions"]), (1, 2))
                self.assertEqual((after["rank"], after["compared_regions"]), (None, 2))
                self.assertEqual(after["value"], 1000)
                component_row, = build_passport(records, component)
                self.assertEqual((component_row["rank"], component_row["compared_regions"]), (1, 2))

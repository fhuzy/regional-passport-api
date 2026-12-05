import csv
import re
from collections.abc import Iterator, Mapping
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from functools import lru_cache
from io import BytesIO, StringIO
from pathlib import Path
from threading import Lock
from urllib.parse import quote
from urllib.request import HTTPRedirectHandler, build_opener
from xml.etree.ElementTree import ParseError
from zipfile import BadZipFile

from openpyxl import load_workbook
from openpyxl.utils.exceptions import InvalidFileException

from cleaning import COLUMNS, cell_text, parse_number, parse_year
from regions import normalize_region


REVISION = "ba6c96eb0e8e88b3eeeee5a4e1720198d4ebd7e0"
GITHUB_PATH = f"https://raw.githubusercontent.com/DarkSwordman999/socioeconomic-factors-analysis/{REVISION}/data/raw/"
SNAPSHOT = Path(__file__).resolve().parent / "data" / "github_rosstat_2019_2023.csv"
SUPPLEMENT = SNAPSHOT.with_name("passport_supplement_2019_2023.csv")
SUPPLEMENT_URL = "https://raw.githubusercontent.com/fhuzy/regional-passport-api/main/data/" + SUPPLEMENT.name
YEARS = range(2019, 2024)
MAX_BOOK_BYTES = 3_000_000
MILLION = 1_000_000
SOURCE_LOCK = Lock()


class NoRedirects(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


@dataclass(frozen=True)
class Sheet:
    name: str
    indicator: str
    factor: int = 1
    offset: int = 0


WORKBOOKS = {
    "Раздел 1 - Население.xlsx": (Sheet("1.2.", "population", factor=1000),),
    "Раздел 2 - Труд.xlsx": (Sheet("2.10.1.", "unemployment"),),
    "Раздел 3 - Уровень жизни населения.xlsx": (Sheet("3.4.", "average_wage_rub"), Sheet("3.12.", "poverty")),
    "Раздел 8 - Валовой региональный продукт.xlsx": (
        Sheet("8.1.", "grp_rub", factor=MILLION),
        Sheet("8.2.", "grp_per_capita_rub"),
        Sheet("8.3.", "grp_real_growth", offset=-100),
    ),
    "Раздел 10 - Инвестиции.xlsx": (Sheet("10.1.", "investment_rub", factor=MILLION),),
    "Раздел 12 - Промышленное производство.xlsx": (Sheet("12.3.2.", "industrial_index"),),
    "Раздел 15 - Торговля и услуги населению.xlsx": (Sheet("15.1.", "retail_turnover_rub", factor=MILLION),),
    "Раздел 19 - Финансы.xlsx": (
        Sheet("19.1.", "budget_revenue_rub", factor=MILLION),
        Sheet("19.2.", "budget_expenses_rub", factor=MILLION),
    ),
    "Раздел 20 - Цены и тарифы.xlsx": (Sheet("20.1.", "inflation", offset=-100),),
}

RETAIL_REGION_NAMES = {
    "Ханты-Мансийский автономный": "Ханты-Мансийский автономный округ — Югра",
    "Ямало-Ненецкий автономный округ – Югра": "Ямало-Ненецкий автономный округ",
}
BUDGET_REGION_NAMES = {
    "Архангельская область": "Архангельская область без автономного округа",
    "Тюменская область": "Тюменская область без автономных округов",
}
MISSING = {"", "-", "–", "—", "…", "...", "х", "x"}


def sheet_records(rows: Iterator[tuple], sheet: Sheet) -> Iterator[tuple]:
    for row in rows:
        if row and row[0] is None:
            year_columns = [(year, index) for index, cell in enumerate(row) if (year := parse_year(cell)) in YEARS]
            if [year for year, _ in year_columns] == list(YEARS):
                break
    else:
        raise ValueError(f"На листе {sheet.name} не найдены годы")

    for row in rows:
        # Убираем сноски, мягкий перенос и латинскую p из названий в исходных книгах.
        name = cell_text(row[0]).replace("\xad", "").replace("p", "р")
        name = re.sub(r"\s*\d+\)\s*$", "", name)
        if sheet.name == "15.1.":
            name = RETAIL_REGION_NAMES.get(name, name)
        if sheet.name in {"19.1.", "19.2."}:
            name = BUDGET_REGION_NAMES.get(name, name)
        region = normalize_region(name)
        if not region:
            continue

        for year, index in year_columns:
            cell = cell_text(row[index])
            if cell.casefold() in MISSING:
                continue
            number = parse_number(cell)
            precision = 2 if sheet.factor > 1 else 8
            value = round((number + sheet.offset) * sheet.factor, precision) if number is not None else cell
            yield region, year, sheet.indicator, value


def github_csv(books: Mapping[str, bytes]) -> str:
    output = StringIO()
    writer = csv.writer(output, delimiter=";", lineterminator="\n")
    writer.writerow(COLUMNS)
    budget = {}
    for filename, sheets in WORKBOOKS.items():
        workbook = load_workbook(BytesIO(books[filename]), read_only=True, data_only=True, keep_links=False)
        try:
            for sheet in sheets:
                rows = workbook[sheet.name].iter_rows(values_only=True)
                for region, year, indicator, value in sheet_records(rows, sheet):
                    writer.writerow((region, year, indicator, value))
                    if indicator in {"budget_revenue_rub", "budget_expenses_rub"} and isinstance(value, float):
                        budget.setdefault((region, year), {})[indicator] = value
        finally:
            workbook.close()

    for (region, year), values in budget.items():
        if len(values) == 2:
            balance = round(values["budget_revenue_rub"] - values["budget_expenses_rub"], 2)
            writer.writerow((region, year, "budget_balance_rub", balance))
    return output.getvalue()


def download_book(filename: str) -> bytes:
    with build_opener(NoRedirects()).open(GITHUB_PATH + quote(filename), timeout=5) as response:
        content = response.read(MAX_BOOK_BYTES + 1)
    if len(content) > MAX_BOOK_BYTES or not content.startswith(b"PK\x03\x04"):
        raise ValueError("GitHub вернул файл неожиданного формата")
    return content


@lru_cache(maxsize=1)
def download_github_csv() -> str:
    with ThreadPoolExecutor(max_workers=5) as pool:
        books = dict(zip(WORKBOOKS, pool.map(download_book, WORKBOOKS), strict=True))
    return github_csv(books)


def github_dataset() -> tuple[str, str]:
    # При нескольких одновременных запросах скачиваем общий набор один раз.
    with SOURCE_LOCK:
        try:
            return download_github_csv(), "github"
        except (OSError, ValueError, BadZipFile, InvalidFileException, KeyError, ParseError):
            return SNAPSHOT.read_text(encoding="utf-8"), "github-snapshot"


@lru_cache(maxsize=1)
def supplementary_dataset() -> tuple[str, str]:
    local = SUPPLEMENT.read_bytes()
    try:
        with build_opener(NoRedirects()).open(SUPPLEMENT_URL, timeout=4) as response:
            published = response.read(len(local) + 1)
        # Версия на GitHub должна совпадать с таблицей, проверенной для этой версии сервиса.
        if published == local:
            return published.decode("utf-8"), "github"
    except OSError:
        pass
    return local.decode("utf-8"), "snapshot"


def add_supplement(base: str, supplement: str) -> str:
    output = StringIO()
    output.write(base)
    writer = csv.writer(output, delimiter=";", lineterminator="\n")
    consolidated_revenue = {
        (row["region"], row["year"]): value
        for row in csv.DictReader(StringIO(base), delimiter=";")
        if row["indicator"] == "budget_revenue_rub" and (value := parse_number(row["value"])) is not None
    }
    amounts: dict[str, dict[tuple[str, str], float]] = {
        code: {} for code in ("state_debt_rub", "tax_nontax_rub", "published_debt_load", "federal_transfers_rub")
    }

    for row in csv.DictReader(StringIO(supplement), delimiter=";"):
        region, year, code, value = (row[column] for column in COLUMNS)
        if code in amounts:
            number = parse_number(value)
            if number is not None:
                amounts[code][region, year] = number
        if code not in {"published_debt_load", "federal_transfers_rub"}:
            writer.writerow((region, year, code, value))

    # Долг и собственные доходы относятся к бюджету субъекта, без муниципальных бюджетов.
    for key, debt in amounts["state_debt_rub"].items():
        revenue = amounts["tax_nontax_rub"].get(key, 0)
        load = round(debt / revenue * 100, 2) if revenue > 0 else amounts["published_debt_load"].get(key)
        if load is not None:
            writer.writerow((*key, "debt_load", load))

    # Федеральные поступления сравниваем с полными доходами консолидированного бюджета.
    for key, transfers in amounts["federal_transfers_rub"].items():
        revenue = consolidated_revenue.get(key, 0)
        if revenue > 0:
            writer.writerow((*key, "federal_transfer_share", round(transfers / revenue * 100, 2)))
    return output.getvalue()

import math
import re
from collections.abc import Iterator, Sequence
from typing import TypedDict

from regions import normalize_region


COLUMNS = ("region", "year", "indicator", "value")
HEADER_ALIASES = {
    "регион": "region",
    "год": "year",
    "показатель": "indicator",
    "значение": "value",
}
REGION_ERROR = "Укажи название региона из справочника в столбце region"
INDICATOR_ERROR = "Укажи название показателя в столбце indicator"
VALUE_ERROR = "Укажи число в столбце value"
NUMBER = re.compile(
    r"[+-]?(?:(?:[0-9]+|[0-9]{1,3}(?: [0-9]{3})+)(?:[.,][0-9]+)?|[.,][0-9]+)"
    r"(?:[eE][+-]?[0-9]+)?"
)


class TableHeaderError(Exception):
    pass


class Record(TypedDict):
    region: str
    year: int
    indicator: str
    value: float


class RowError(TypedDict):
    row: int
    reasons: list[str]
    values: list[str | None]


class CleanedTable(TypedDict):
    records: list[Record]
    errors: list[RowError]


def cell_text(value: object) -> str:
    return "" if value is None else str(value).strip()


def parse_year(value: object) -> int | None:
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    text = cell_text(value)
    return int(text) if re.fullmatch(r"[1-9][0-9]{3}", text) else None


def parse_number(value: object) -> float | None:
    text = cell_text(value).replace("\u00a0", " ").replace("\u202f", " ").replace("−", "-")
    if not NUMBER.fullmatch(text):
        return None

    number = float(text.replace(" ", "").replace(",", "."))
    return number if math.isfinite(number) else None


def parse_indicator(value: object) -> str:
    return " ".join(value.casefold().split()) if isinstance(value, str) else ""


def parse_record(cells: Sequence[object]) -> tuple[Record | None, list[str]]:
    raw_region, raw_year, raw_indicator, raw_value = cells
    region = normalize_region(cell_text(raw_region))
    year = parse_year(raw_year)
    indicator = parse_indicator(raw_indicator)
    value = parse_number(raw_value)
    if region and year is not None and indicator and value is not None:
        return {"region": region, "year": year, "indicator": indicator, "value": value}, []

    reasons = []
    if not region:
        reasons.append(REGION_ERROR)
    if year is None:
        reasons.append("Укажи четырёхзначный год в столбце year")
    if not indicator:
        reasons.append(INDICATOR_ERROR)
    if value is None:
        reasons.append(VALUE_ERROR)
    return None, reasons


def header_name(value: object) -> str | int:
    year = parse_year(value)
    if year is not None:
        return year
    name = cell_text(value).casefold()
    return HEADER_ALIASES.get(name, name)


def read_header(row: Sequence[object], header_row: int) -> dict[str | int, int]:
    header = [header_name(cell) for cell in row]
    # XLSX может добавлять пустые ячейки справа до общей ширины листа.
    while header and header[-1] == "":
        header.pop()

    columns = {name: index for index, name in enumerate(header)}
    named_columns = {name for name in columns if isinstance(name, str)}
    is_long = set(columns) == set(COLUMNS)
    is_wide = named_columns == {"region", "indicator"} and len(columns) > len(named_columns)
    if len(columns) != len(header) or not (is_long or is_wide):
        raise TableHeaderError(
            f"В строке {header_row} нужны столбцы region, year, indicator и value "
            "или region, indicator и один или несколько столбцов с четырёхзначными годами. "
            "Названия и годы не должны повторяться."
        )
    return columns


def parse_wide_row(
    raw_region: object, raw_indicator: object, year_values: Sequence[tuple[int, object]],
) -> tuple[list[Record], list[str]]:
    region = normalize_region(cell_text(raw_region))
    indicator = parse_indicator(raw_indicator)
    records: list[Record] = []
    reasons = []
    if not region or not indicator:
        years = ", ".join(str(year) for year, _ in year_values)
        if not region:
            reasons.append(f"{REGION_ERROR} для значений за {years}")
        if not indicator:
            reasons.append(f"{INDICATOR_ERROR} для значений за {years}")

    # У региона и показателя одна ячейка на строку, а значений может быть несколько.
    for year, raw_value in year_values:
        value = parse_number(raw_value)
        if value is None:
            reasons.append(f"Укажи числовое значение в столбце {year}")
        elif region and indicator:
            records.append({"region": region, "year": year, "indicator": indicator, "value": value})
    return records, reasons


def clean_table(rows: Iterator[Sequence[object]], *, header_row: int = 1) -> CleanedTable:
    columns = read_header(next(rows, ()), header_row)
    year_columns = [(name, index) for name, index in columns.items() if isinstance(name, int)]
    records: list[Record] = []
    errors: list[RowError] = []
    first_rows: dict[tuple[str, int, str], int] = {}

    for row_number, row in enumerate(rows, start=header_row + 1):
        if not any(cell_text(value) for value in row):
            continue

        if len(row) < len(columns) or any(cell_text(value) for value in row[len(columns):]):
            candidates = []
            reasons = ["Число значений в строке не совпадает с заголовком"]
        elif year_columns:
            candidates, reasons = parse_wide_row(
                row[columns["region"]], row[columns["indicator"]],
                [(year, row[index]) for year, index in year_columns],
            )
        else:
            record, reasons = parse_record([row[columns[name]] for name in COLUMNS])
            candidates = [] if record is None else [record]

        for record in candidates:
            # После нормализации разные написания одного региона считаются дублем.
            key = (record["region"], record["year"], record["indicator"])
            if key not in first_rows:
                first_rows[key] = row_number
                records.append(record)
                continue
            duplicate = f"Повтор региона, года и показателя из строки {first_rows[key]}"
            if year_columns:
                duplicate = f"{duplicate} за {record['year']} год"
            reasons.append(duplicate)

        if reasons:
            errors.append({
                "row": row_number,
                "reasons": reasons,
                "values": [str(value) if value is not None else None for value in row],
            })

    return {"records": records, "errors": errors}

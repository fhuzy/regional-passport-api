import math
import re
from collections.abc import Iterator, Sequence
from typing import TypedDict

from regions import normalize_region


COLUMNS = ("region", "year", "indicator", "value")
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


def parse_record(cells: Sequence[object]) -> tuple[Record | None, list[str]]:
    raw_region, raw_year, raw_indicator, raw_value = cells
    region = normalize_region(cell_text(raw_region))
    year = parse_year(raw_year)
    indicator = " ".join(raw_indicator.casefold().split()) if isinstance(raw_indicator, str) else ""
    value = parse_number(raw_value)
    if region and year is not None and indicator and value is not None:
        return {"region": region, "year": year, "indicator": indicator, "value": value}, []

    reasons = []
    if not region:
        reasons.append("Укажи название региона из справочника в столбце region")
    if year is None:
        reasons.append("Укажи четырёхзначный год в столбце year")
    if not indicator:
        reasons.append("Укажи название показателя в столбце indicator")
    if value is None:
        reasons.append("Укажи число в столбце value")
    return None, reasons


def clean_table(rows: Iterator[Sequence[object]]) -> CleanedTable:
    header = [cell_text(cell).casefold() for cell in next(rows, ())]
    # XLSX может добавлять пустые ячейки справа до общей ширины листа.
    while header and not header[-1]:
        header.pop()
    if len(header) != len(COLUMNS) or set(header) != set(COLUMNS):
        raise TableHeaderError("В первой строке нужны столбцы region, year, indicator и value, каждый по одному разу.")

    indices = [header.index(name) for name in COLUMNS]
    records: list[Record] = []
    errors: list[RowError] = []
    first_rows: dict[tuple[str, int, str], int] = {}

    for row_number, row in enumerate(rows, start=2):
        if not any(cell_text(value) for value in row):
            continue

        if len(row) < len(header) or any(cell_text(value) for value in row[len(header):]):
            record = None
            reasons = ["Число значений в строке не совпадает с заголовком"]
        else:
            record, reasons = parse_record([row[index] for index in indices])

        if record is not None:
            # После нормализации разные написания одного региона считаются дублем.
            key = (record["region"], record["year"], record["indicator"])
            if key not in first_rows:
                first_rows[key] = row_number
                records.append(record)
                continue
            reasons = [f"Повтор региона, года и показателя из строки {first_rows[key]}"]

        errors.append({
            "row": row_number,
            "reasons": reasons,
            "values": [str(value) if value is not None else None for value in row],
        })

    return {"records": records, "errors": errors}

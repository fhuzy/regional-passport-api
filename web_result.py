import csv
import math
from decimal import Decimal, ROUND_HALF_UP, localcontext
from io import StringIO
from unicodedata import category

from indicators import INDICATORS, STRUCTURE_LABEL, STRUCTURE_SECTORS, Indicator

CSV_COLUMNS = (
    "Регион", "Показатель", "Единица измерения", "Год", "Значение",
    "Изменение к прошлому году, %", "Место", "Регионов в сравнении", "На душу населения",
)
FORMULA_STARTS = frozenset("=+-@＝＋－＠")


def format_number(value: int | float, *, scientific: bool = False, signed: bool = False) -> str:
    # Округляем десятичное представление, как при форматировании в браузере.
    number = Decimal(str(value))
    with localcontext() as context:
        context.rounding = ROUND_HALF_UP
        text = f"{number:.2E}" if scientific else f"{number:,.2f}"

    mantissa, _, exponent = text.partition("E")
    formatted = mantissa.rstrip("0").rstrip(".").replace(",", "\u00a0").replace(".", ",")
    if signed:
        if formatted in {"0", "-0"}:
            return "0"
        if value > 0:
            formatted = f"+{formatted}"
    return f"{formatted}E{int(exponent)}" if exponent else formatted


def format_value(value: int | float | None, unit: str) -> str:
    if value is None or not math.isfinite(value):
        return "—"
    formatted = format_number(value, scientific=0 < abs(value) < 0.01)
    return f"{formatted} {unit}" if unit else formatted


def passport_context(result: dict) -> dict:
    rows = []
    years = []
    indicators = set()
    structure = {}
    for row in result["indicators"]:
        code = row["indicator"]
        indicator = INDICATORS.get(code, Indicator(code))
        change = row["change_percent"] if indicator.change_unit == "%" else row.get("change_value")
        change_text = "—"
        direction = ""
        if change is not None and math.isfinite(change):
            change_text = f"{format_number(change, signed=True)} {indicator.change_unit}"
            if change != 0:
                direction = "up" if change > 0 else "down"

        rank_text = "—"
        if row["rank"] is not None:
            rank_text = f'{format_number(row["rank"])} из {format_number(row["compared_regions"])}'

        display_row = {
            "name": indicator.name,
            "year": row["year"],
            "value": format_value(row["value"], indicator.unit),
            "change": change_text,
            "direction": direction,
            "rank": rank_text,
            "per_capita": format_value(row["per_capita"], indicator.unit),
        }
        years.append(row["year"])
        if code in STRUCTURE_SECTORS:
            structure.setdefault(row["year"], []).append({**display_row, "share": row["value"]})
            indicators.add(STRUCTURE_LABEL)
        else:
            rows.append(display_row)
            indicators.add(code)

    summary = f"Показателей — {format_number(len(indicators))}"
    if years:
        first_year, last_year = min(years), max(years)
        year_range = str(first_year) if first_year == last_year else f"{first_year}–{last_year}"
        summary = f"{year_range} · {summary}"
    return {
        "result": result,
        "rows": rows,
        "summary": summary,
        "structure_label": STRUCTURE_LABEL,
        "structure": {
            year: sorted(items, key=lambda row: row["share"], reverse=True)
            for year, items in sorted(structure.items(), reverse=True)
        },
    }


def csv_cell(value: int | float | str | None) -> str:
    if value is None:
        return ""
    if isinstance(value, (int, float)):
        return str(value).removesuffix(".0").replace(".", ",") if math.isfinite(value) else ""

    # Апостроф заставляет табличный редактор прочитать название как текст.
    first = next((char for char in value if not char.isspace() and category(char) != "Cf"), "")
    if value.startswith(("\t", "\r", "\n")) or first in FORMULA_STARTS:
        return f"'{value}"
    return value


def make_passport_csv(result: dict) -> str:
    output = StringIO(newline="")
    # BOM помогает Excel распознать кодировку с кириллицей.
    output.write("\ufeff")
    writer = csv.writer(output, delimiter=";", lineterminator="\r\n")
    has_other_changes = any(row.get("change_value") is not None for row in result["indicators"])
    extra_columns = ("Абсолютное изменение к прошлому году", "Единица абсолютного изменения") if has_other_changes else ()
    writer.writerow((*CSV_COLUMNS, *extra_columns))
    for row in result["indicators"]:
        code = row["indicator"]
        indicator = INDICATORS.get(code, Indicator(code))
        name = f"{STRUCTURE_LABEL}: {indicator.name}" if code in STRUCTURE_SECTORS else indicator.name
        values = (
            result["region"], name, indicator.unit, row["year"], row["value"], row["change_percent"],
            row["rank"], row["compared_regions"], row["per_capita"],
        )
        if has_other_changes:
            change = row.get("change_value")
            values += (change, indicator.change_unit if change is not None else "")
        writer.writerow(csv_cell(value) for value in values)
    return output.getvalue()

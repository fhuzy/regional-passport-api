import math
from collections.abc import Iterator
from typing import NotRequired, TypedDict

import pandas as pd

from cleaning import Record
from indicators import INDICATORS, Indicator


POPULATION = "population"
OBLAST_COMPONENTS = {
    "Архангельская область": (
        "Ненецкий автономный округ",
        "Архангельская область без автономного округа",
    ),
    "Тюменская область": (
        "Ханты-Мансийский автономный округ — Югра",
        "Ямало-Ненецкий автономный округ",
        "Тюменская область без автономных округов",
    ),
}


class PassportRow(TypedDict):
    indicator: str
    year: int
    value: float
    change_percent: float | None
    change_value: NotRequired[float | None]
    change_unit: NotRequired[str]
    rank: int | None
    compared_regions: int
    per_capita: float | None


def finite_number(value: float) -> float | None:
    return float(value) if math.isfinite(value) else None


def build_passport(records: list[Record], region: str) -> list[PassportRow]:
    return [row for _, row in passport_rows(records, region)]


def passport_rows(records: list[Record], region: str | None = None) -> Iterator[tuple[str, PassportRow]]:
    if not records:
        return

    table = pd.DataFrame.from_records(records)
    # Сравниваем значения одного показателя за один и тот же год.
    group_keys = [table["indicator"], table["year"]]
    excluded = pd.Series(False, index=table.index)
    for oblast, components in OBLAST_COMPONENTS.items():
        # Убираем область целиком, если в той же группе есть хоть одна её часть.
        has_component = table["region"].isin(components).groupby(group_keys).transform("any")
        excluded |= table["region"].eq(oblast) & has_component

    ascending = {code for code, indicator in INDICATORS.items() if indicator.ascending}
    rank_values = table["value"].where(~table["indicator"].isin(ascending), -table["value"])
    ranking = rank_values.mask(excluded).groupby(group_keys)
    table["rank"] = ranking.rank(ascending=False, method="min")
    table["compared_regions"] = ranking.transform("count")
    selected = table if region is None else table.loc[table["region"].eq(region)]

    # Сдвиг года даёт сравнение именно с предыдущим календарным годом.
    previous = selected[["region", "indicator", "year", "value"]].rename(columns={"value": "previous_value"})
    previous["year"] += 1
    selected = selected.merge(previous, on=["region", "indicator", "year"], how="left")
    selected["difference"] = selected["value"] - selected["previous_value"]
    prior = selected["previous_value"].where(selected["previous_value"].ne(0))
    difference = selected["value"] - prior
    change = difference / prior
    # При вычитании очень больших чисел разность может выйти за диапазон float.
    overflow = difference.abs().eq(math.inf)
    change.loc[overflow] = selected.loc[overflow, "value"] / prior.loc[overflow] - 1
    selected["change_percent"] = change * 100

    # Подставляем численность выбранного региона за тот же год.
    population = selected.loc[selected["indicator"].eq(POPULATION), ["region", "year", "value"]]
    population = population.rename(columns={"value": "population"})
    selected = selected.merge(population, on=["region", "year"], how="left")
    population_by_year = selected["population"].where(selected["population"].gt(0))
    excluded_per_capita = {code for code, indicator in INDICATORS.items() if not indicator.per_capita}
    selected["per_capita"] = (selected["value"] / population_by_year).where(~selected["indicator"].isin(excluded_per_capita))

    # Преобразуем числа pandas в обычные числа Python, а пропуски в JSON null.
    for row in selected.sort_values(["region", "indicator", "year"]).itertuples(index=False):
        indicator = INDICATORS.get(row.indicator, Indicator(row.indicator))
        uses_percent = indicator.change_unit == "%"
        passport_row: PassportRow = {
            "indicator": row.indicator,
            "year": int(row.year),
            "value": float(row.value),
            "change_percent": finite_number(row.change_percent) if uses_percent else None,
            "rank": None if pd.isna(row.rank) else int(row.rank),
            "compared_regions": int(row.compared_regions),
            "per_capita": finite_number(row.per_capita),
        }
        if not uses_percent:
            passport_row["change_value"] = finite_number(row.difference)
            passport_row["change_unit"] = indicator.change_unit
        yield row.region, passport_row

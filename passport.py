import math
from typing import TypedDict

import pandas as pd

from cleaning import Record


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
    rank: int | None
    compared_regions: int
    per_capita: float | None


def finite_number(value: float) -> float | None:
    return float(value) if math.isfinite(value) else None


def build_passport(records: list[Record], region: str) -> list[PassportRow]:
    if not records:
        return []

    table = pd.DataFrame.from_records(records)
    # Сравниваем значения одного показателя за один и тот же год.
    group_keys = [table["indicator"], table["year"]]
    excluded = pd.Series(False, index=table.index)
    for oblast, components in OBLAST_COMPONENTS.items():
        # Убираем область целиком, если в той же группе есть хоть одна её часть.
        has_component = table["region"].isin(components).groupby(group_keys).transform("any")
        excluded |= table["region"].eq(oblast) & has_component

    ranking = table["value"].mask(excluded).groupby(group_keys)
    table["rank"] = ranking.rank(ascending=False, method="min")
    table["compared_regions"] = ranking.transform("count")
    selected = table.loc[table["region"].eq(region)]

    # Сдвиг года даёт сравнение именно с предыдущим календарным годом.
    previous = selected[["indicator", "year", "value"]].rename(columns={"value": "previous_value"})
    previous["year"] += 1
    selected = selected.merge(previous, on=["indicator", "year"], how="left")
    prior = selected["previous_value"].where(selected["previous_value"].ne(0))
    difference = selected["value"] - prior
    change = difference / prior
    # При вычитании очень больших чисел разность может выйти за диапазон float.
    overflow = difference.abs().eq(math.inf)
    change.loc[overflow] = selected.loc[overflow, "value"] / prior.loc[overflow] - 1
    selected["change_percent"] = change * 100

    # Подставляем численность выбранного региона за тот же год.
    population = selected.loc[selected["indicator"].eq(POPULATION), ["year", "value"]]
    population = population.rename(columns={"value": "population"})
    selected = selected.merge(population, on="year", how="left")
    population_by_year = selected["population"].where(selected["population"].gt(0))
    selected["per_capita"] = (selected["value"] / population_by_year).where(selected["indicator"].ne(POPULATION))

    # Преобразуем числа pandas в обычные числа Python, а пропуски в JSON null.
    return [
        {
            "indicator": row.indicator,
            "year": int(row.year),
            "value": float(row.value),
            "change_percent": finite_number(row.change_percent),
            "rank": None if pd.isna(row.rank) else int(row.rank),
            "compared_regions": int(row.compared_regions),
            "per_capita": finite_number(row.per_capita),
        }
        for row in selected.sort_values(["indicator", "year"]).itertuples(index=False)
    ]

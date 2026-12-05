from bisect import bisect_left
from dataclasses import dataclass
from functools import lru_cache
from io import BytesIO
from statistics import quantiles

from cleaning import Record, clean_table
from github_data import add_supplement
from indicators import INDICATORS
from passport import passport_rows
from table_reader import iter_csv_rows
from web_result import format_number, format_value


@dataclass(frozen=True)
class Tile:
    row: int
    column: int
    label: str
    region: str
    source: str = ""


# Плотная плиточная схема по мотивам опубликованных картоидов России.
# Она сохраняет направление с запада на восток и положение групп регионов.
# Области с автономными округами показаны без отдельно нанесённых округов.
TILES = (
    Tile(1, 5, "МУР", "Мурманская область"),
    Tile(1, 14, "МАГ", "Магаданская область"),
    Tile(1, 15, "ЧАО", "Чукотский автономный округ"),
    Tile(2, 3, "СПБ", "Санкт-Петербург"),
    Tile(2, 4, "ЛЕН", "Ленинградская область"),
    Tile(2, 5, "КАР", "Республика Карелия"),
    Tile(2, 6, "АРХ", "Архангельская область", "Архангельская область без автономного округа"),
    Tile(2, 7, "НАО", "Ненецкий автономный округ"),
    Tile(2, 8, "КОМИ", "Республика Коми"),
    Tile(2, 9, "ЯНАО", "Ямало-Ненецкий автономный округ"),
    Tile(2, 10, "ЮГРА", "Ханты-Мансийский автономный округ — Югра"),
    Tile(2, 11, "ТОМ", "Томская область"),
    Tile(2, 12, "КРС", "Красноярский край"),
    Tile(2, 13, "ЯКТ", "Республика Саха (Якутия)"),
    Tile(2, 14, "ХАБ", "Хабаровский край"),
    Tile(2, 15, "КАМ", "Камчатский край"),
    Tile(3, 2, "КЛГ", "Калининградская область"),
    Tile(3, 3, "ПСК", "Псковская область"),
    Tile(3, 4, "НОВ", "Новгородская область"),
    Tile(3, 5, "ВЛГ", "Вологодская область"),
    Tile(3, 6, "КОС", "Костромская область"),
    Tile(3, 7, "КИР", "Кировская область"),
    Tile(3, 8, "ПЕР", "Пермский край"),
    Tile(3, 9, "СВЕ", "Свердловская область"),
    Tile(3, 10, "ТЮМ", "Тюменская область", "Тюменская область без автономных округов"),
    Tile(3, 11, "ОМС", "Омская область"),
    Tile(3, 12, "НСО", "Новосибирская область"),
    Tile(3, 13, "ИРК", "Иркутская область"),
    Tile(3, 14, "АМУ", "Амурская область"),
    Tile(3, 15, "ЕАО", "Еврейская автономная область"),
    Tile(3, 16, "САХ", "Сахалинская область"),
    Tile(4, 3, "СМЛ", "Смоленская область"),
    Tile(4, 4, "ТВЕ", "Тверская область"),
    Tile(4, 5, "ЯРЛ", "Ярославская область"),
    Tile(4, 6, "ИВА", "Ивановская область"),
    Tile(4, 7, "НИЖ", "Нижегородская область"),
    Tile(4, 8, "УДМ", "Удмуртская Республика"),
    Tile(4, 9, "ЧЕЛ", "Челябинская область"),
    Tile(4, 10, "КУР", "Курганская область"),
    Tile(4, 11, "АЛК", "Алтайский край"),
    Tile(4, 12, "КЕМ", "Кемеровская область"),
    Tile(4, 13, "БУР", "Республика Бурятия"),
    Tile(4, 14, "ЗАБ", "Забайкальский край"),
    Tile(4, 15, "ПРИ", "Приморский край"),
    Tile(5, 2, "БРЯ", "Брянская область"),
    Tile(5, 3, "КЛЖ", "Калужская область"),
    Tile(5, 4, "МОБ", "Московская область"),
    Tile(5, 5, "МСК", "Москва"),
    Tile(5, 6, "ВЛД", "Владимирская область"),
    Tile(5, 7, "РЯЗ", "Рязанская область"),
    Tile(5, 8, "МЭЛ", "Республика Марий Эл"),
    Tile(5, 9, "ЧУВ", "Чувашская Республика"),
    Tile(5, 10, "ТАТ", "Республика Татарстан"),
    Tile(5, 11, "БАШ", "Республика Башкортостан"),
    Tile(5, 12, "РАЛ", "Республика Алтай"),
    Tile(5, 13, "ХАК", "Республика Хакасия"),
    Tile(5, 14, "ТЫВ", "Республика Тыва"),
    Tile(6, 2, "КРК", "Курская область"),
    Tile(6, 3, "ОРЛ", "Орловская область"),
    Tile(6, 4, "ТУЛ", "Тульская область"),
    Tile(6, 5, "ЛИП", "Липецкая область"),
    Tile(6, 6, "ТАМ", "Тамбовская область"),
    Tile(6, 7, "МОР", "Республика Мордовия"),
    Tile(6, 8, "ПЕН", "Пензенская область"),
    Tile(6, 9, "УЛЬ", "Ульяновская область"),
    Tile(6, 10, "САМ", "Самарская область"),
    Tile(6, 11, "ОРЕ", "Оренбургская область"),
    Tile(7, 2, "БЕЛ", "Белгородская область"),
    Tile(7, 3, "ЛНР", "Луганская Народная Республика"),
    Tile(7, 4, "ВОР", "Воронежская область"),
    Tile(7, 5, "РОС", "Ростовская область"),
    Tile(7, 6, "ВГД", "Волгоградская область"),
    Tile(7, 7, "СРТ", "Саратовская область"),
    Tile(7, 8, "АСТ", "Астраханская область"),
    Tile(8, 1, "ХЕР", "Херсонская область"),
    Tile(8, 2, "ЗАП", "Запорожская область"),
    Tile(8, 3, "ДНР", "Донецкая Народная Республика"),
    Tile(8, 4, "КРА", "Краснодарский край"),
    Tile(8, 5, "АДГ", "Республика Адыгея"),
    Tile(8, 6, "СТА", "Ставропольский край"),
    Tile(8, 7, "КЛМ", "Республика Калмыкия"),
    Tile(9, 1, "СЕВ", "Севастополь"),
    Tile(9, 2, "КРМ", "Республика Крым"),
    Tile(9, 3, "КЧР", "Карачаево-Черкесская Республика"),
    Tile(9, 4, "КБР", "Кабардино-Балкарская Республика"),
    Tile(9, 5, "РСО", "Республика Северная Осетия — Алания"),
    Tile(9, 6, "ИНГ", "Республика Ингушетия"),
    Tile(9, 7, "ЧЕЧ", "Чеченская Республика"),
    Tile(9, 8, "ДАГ", "Республика Дагестан"),
)
MAP_ROWS = max(tile.row for tile in TILES)
MAP_COLUMNS = max(tile.column for tile in TILES)
MAP_ICON = tuple(sorted({((tile.row + 1) // 2, (tile.column + 1) // 2) for tile in TILES}))
COLORS = ("#e3eff5", "#b3d5e3", "#7cb3c9", "#377b9f", "#154566")


@lru_cache(maxsize=2)
def map_records(base: str, supplement: str) -> list[Record]:
    content = add_supplement(base, supplement)
    with BytesIO(content.encode("utf-8")) as file:
        return clean_table(iter_csv_rows(file))["records"]


def map_context(records: list[Record], indicator_code: str, year: int) -> dict:
    indicator = INDICATORS[indicator_code]
    regions_with_data = {row["region"] for row in records}
    selected = [
        row for row in records
        if row["indicator"] == indicator_code and row["year"] in (year - 1, year)
    ]
    results = {region: row for region, row in passport_rows(selected) if row["year"] == year}
    tile_regions = (tile.source or tile.region for tile in TILES)
    values = sorted(results[region]["value"] for region in tile_regions if region in results)

    # Квантили улучшают читаемость карты, когда несколько регионов сильно отличаются по масштабу.
    limits = []
    if len(values) > 1:
        limits = sorted({q for q in quantiles(values, n=5, method="inclusive") if q < values[-1]})
    colors = [COLORS[i * 4 // len(limits)] for i in range(len(limits) + 1)] if limits else [COLORS[2]]
    boundaries = [values[0], *limits, values[-1]] if values else []
    legend = [
        {"color": color, "start": format_number(start), "end": format_number(end)}
        for color, start, end in zip(colors, boundaries, boundaries[1:])
    ]
    tiles = []
    for tile in TILES:
        region = tile.source or tile.region
        row = results.get(region)
        entry = {"tile": tile, "passport_region": region if region in regions_with_data else ""}
        if row is None:
            tiles.append({**entry, "value": "Нет данных", "change": "—", "rank": "—", "available": False})
            continue
        change = row.get("change_value", row["change_percent"])
        value = row["value"]
        band = bisect_left(limits, value)
        tiles.append({
            **entry,
            "available": True,
            "color": colors[band],
            "dark": colors[band] in COLORS[3:],
            "value": format_value(value, indicator.unit),
            "change": f"{format_number(change, signed=True)} {indicator.change_unit}" if change is not None else "—",
            "rank": f'{row["rank"]} из {row["compared_regions"]}' if row["rank"] is not None else "—",
        })
    return {
        "tiles": tiles, "legend": legend, "count": len(values), "unit": indicator.unit,
        "map_rows": MAP_ROWS, "map_columns": MAP_COLUMNS,
    }

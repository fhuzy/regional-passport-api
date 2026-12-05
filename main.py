import csv
from contextlib import closing
from itertools import islice
from pathlib import Path
from sys import maxsize
from typing import Annotated
from xml.etree.ElementTree import ParseError
from zipfile import BadZipFile

from fastapi import FastAPI, Form, HTTPException, Query, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from openpyxl.utils.exceptions import InvalidFileException

from cleaning import CleanedTable, TableHeaderError, clean_table
from github_data import add_supplement, github_dataset, supplementary_dataset
from indicators import INDICATORS, STRUCTURE_LABEL, STRUCTURE_SECTORS
from passport import build_passport
from region_map import MAP_ICON, map_context, map_records
from regions import normalize_region
from table_reader import iter_csv_rows, iter_xlsx_rows
from web_result import make_passport_csv, passport_context


PROJECT_DIR = Path(__file__).resolve().parent
WEB_DIR = PROJECT_DIR / "web"
HeaderRow = Annotated[int, Query(ge=1, le=maxsize, description="Номер строки заголовка")]
SelectedYear = Annotated[int | None, Query(ge=1000, le=9999, description="Год паспорта")]

app = FastAPI(title="Мини-паспорт региона")
app.mount("/static", StaticFiles(directory=WEB_DIR), name="static")
templates = Jinja2Templates(directory=WEB_DIR)


@app.get("/", include_in_schema=False)
def home(request: Request) -> HTMLResponse:
    return templates.TemplateResponse(request, "index.html", {"map_icon": MAP_ICON})


@app.get("/map", response_class=HTMLResponse, include_in_schema=False)
def heatmap(
    request: Request, indicator: str = "average_wage_rub", year: SelectedYear = None,
    region: str = "Челябинская область",
) -> HTMLResponse:
    if indicator not in INDICATORS:
        raise HTTPException(422, "Выберите показатель из списка на карте.")
    base, mode = github_dataset()
    extra, _ = supplementary_dataset()
    records = map_records(base, extra)
    years = sorted({row["year"] for row in records}, reverse=True)
    year = year if year in years else years[0]
    context = map_context(records, indicator, year)
    default_tile = next(item for item in context["tiles"] if item["tile"].label == "ЧЕЛ")
    selected = next((item for item in context["tiles"] if item["tile"].region == region), default_tile)
    return templates.TemplateResponse(request, "map.html", {
        **context, "years": years, "year": year, "selected_indicator": indicator,
        "metrics": {code: metric.name for code, metric in INDICATORS.items() if code not in STRUCTURE_SECTORS},
        "sector_label": STRUCTURE_LABEL, "sectors": STRUCTURE_SECTORS,
        "selected": selected,
        "snapshot": mode == "github-snapshot",
    })


@app.get("/example.csv", include_in_schema=False)
async def example_csv() -> FileResponse:
    return FileResponse(PROJECT_DIR / "data" / "example_rosstat.csv", media_type="text/csv")


@app.get("/example-wide.csv", include_in_schema=False)
async def example_wide_csv() -> FileResponse:
    return FileResponse(PROJECT_DIR / "data" / "example_rosstat_wide.csv", media_type="text/csv")


@app.get("/health", summary="Проверка работы сервиса")
async def health() -> dict[str, str]:
    # Этот маршрут позволяет проверить запуск сервиса без загрузки данных.
    return {"status": "ok"}


@app.get("/github-rosstat.csv", summary="Скачать общую таблицу Росстата с GitHub")
def github_rosstat_csv() -> Response:
    content, mode = github_dataset()
    supplement, supplement_mode = supplementary_dataset()
    return Response(
        add_supplement(content, supplement), media_type="text/csv",
        headers={"X-Regional-Source": mode, "X-Supplement-Source": supplement_mode},
    )


def uploaded_rows(file: UploadFile, header_row: int = 1):
    extension = Path(file.filename or "").suffix.lower()
    readers = {".csv": iter_csv_rows, ".xlsx": iter_xlsx_rows}
    read_rows = readers.get(extension)
    if read_rows is None:
        raise HTTPException(415, "Загрузи файл с расширением .csv или .xlsx.")

    try:
        with closing(read_rows(file.file, header_row=header_row)) as rows:
            yield from rows
    except (csv.Error, InvalidFileException, BadZipFile, ParseError, KeyError, OSError, ValueError):
        raise HTTPException(422, "Не удалось прочитать файл. Проверь его формат и содержимое.") from None


@app.post("/preview", summary="Посмотреть первые строки таблицы")
def preview(file: UploadFile, header_row: HeaderRow = 1):
    with closing(uploaded_rows(file, header_row)) as rows:
        columns = next(rows, None)
        if not columns or all(value is None or value == "" for value in columns):
            raise HTTPException(422, f"В строке {header_row} должны быть названия столбцов.")

        # Берём только пять строк после заголовка.
        return {"columns": columns, "rows": list(islice(rows, 5))}


def read_cleaned_table(file: UploadFile, header_row: int = 1) -> CleanedTable:
    try:
        with closing(uploaded_rows(file, header_row)) as rows:
            return clean_table(rows, header_row=header_row)
    except TableHeaderError as error:
        raise HTTPException(422, str(error)) from error


@app.post("/clean", summary="Очистить таблицу и собрать отчёт об ошибках")
def clean(file: UploadFile, download_errors: bool = False, header_row: HeaderRow = 1):
    result = read_cleaned_table(file, header_row)
    if download_errors:
        return JSONResponse(
            result["errors"],
            headers={"Content-Disposition": 'attachment; filename="row-errors.json"'},
        )
    return result


def passport_result(file: UploadFile, region: str, header_row: int, year: int | None = None):
    region_name = normalize_region(region)
    if region_name is None:
        raise HTTPException(422, "Укажи название региона из справочника.")

    table = read_cleaned_table(file, header_row)
    indicators = build_passport(table["records"], region_name)
    if year is not None:
        # Сначала рассчитываем динамику на всём ряду, затем выбираем год для показа.
        indicators = [row for row in indicators if row["year"] == year]
    if not indicators:
        raise HTTPException(
            404,
            {"message": f"В таблице нет корректных строк для региона «{region_name}».", "errors": table["errors"]},
        )
    return {"region": region_name, "indicators": indicators, "errors": table["errors"]}


@app.post("/passport", summary="Рассчитать экономический паспорт региона")
def passport(file: UploadFile, region: Annotated[str, Form()], header_row: HeaderRow = 1, year: SelectedYear = None):
    return passport_result(file, region, header_row, year)


@app.post("/ui/clean", include_in_schema=False)
def dataset_info(file: UploadFile, header_row: HeaderRow = 1, include_years: bool = False):
    result = read_cleaned_table(file, header_row)
    info = {
        "regions": sorted({record["region"] for record in result["records"]}),
        "record_count": len(result["records"]),
        "error_count": len(result["errors"]),
    }
    if include_years:
        years = {}
        for record in result["records"]:
            years.setdefault(record["region"], set()).add(record["year"])
        info["years"] = {region: sorted(region_years, reverse=True) for region, region_years in years.items()}
    return info


@app.post("/ui/passport", response_class=HTMLResponse, include_in_schema=False)
def passport_view(
    request: Request, file: UploadFile, region: Annotated[str, Form()],
    header_row: HeaderRow = 1, year: SelectedYear = None,
):
    result = passport_result(file, region, header_row, year)
    return templates.TemplateResponse(request, "passport.html", passport_context(result))


@app.post("/ui/passport.csv", include_in_schema=False)
def passport_csv(file: UploadFile, region: Annotated[str, Form()], header_row: HeaderRow = 1, year: SelectedYear = None):
    result = passport_result(file, region, header_row, year)
    return Response(
        make_passport_csv(result),
        media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="passport.csv"'},
    )

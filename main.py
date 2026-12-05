import csv
from contextlib import closing
from itertools import islice
from pathlib import Path
from sys import maxsize
from typing import Annotated
from xml.etree.ElementTree import ParseError
from zipfile import BadZipFile

from fastapi import FastAPI, Form, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from openpyxl.utils.exceptions import InvalidFileException

from cleaning import CleanedTable, TableHeaderError, clean_table
from passport import build_passport
from regions import normalize_region
from table_reader import iter_csv_rows, iter_xlsx_rows


PROJECT_DIR = Path(__file__).resolve().parent
WEB_DIR = PROJECT_DIR / "web"
HeaderRow = Annotated[int, Query(ge=1, le=maxsize, description="Номер строки заголовка")]

app = FastAPI(title="Мини-паспорт региона")
app.mount("/static", StaticFiles(directory=WEB_DIR), name="static")


@app.get("/", include_in_schema=False)
async def home() -> FileResponse:
    return FileResponse(WEB_DIR / "index.html")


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


@app.post("/passport", summary="Рассчитать экономический паспорт региона")
def passport(file: UploadFile, region: Annotated[str, Form()], header_row: HeaderRow = 1):
    region_name = normalize_region(region)
    if region_name is None:
        raise HTTPException(422, "Укажи название региона из справочника.")

    table = read_cleaned_table(file, header_row)
    indicators = build_passport(table["records"], region_name)
    if not indicators:
        raise HTTPException(
            404,
            {"message": f"В таблице нет корректных строк для региона «{region_name}».", "errors": table["errors"]},
        )
    return {"region": region_name, "indicators": indicators, "errors": table["errors"]}

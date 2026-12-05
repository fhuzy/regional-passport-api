import csv
from contextlib import closing
from itertools import islice
from pathlib import Path
from typing import Annotated
from xml.etree.ElementTree import ParseError
from zipfile import BadZipFile

from fastapi import FastAPI, Form, HTTPException, UploadFile
from fastapi.responses import JSONResponse
from openpyxl.utils.exceptions import InvalidFileException

from cleaning import CleanedTable, TableHeaderError, clean_table
from passport import build_passport
from regions import normalize_region
from table_reader import iter_csv_rows, iter_xlsx_rows


app = FastAPI(title="Мини-паспорт региона")


@app.get("/health", summary="Проверка работы сервиса")
async def health() -> dict[str, str]:
    # Этот маршрут позволяет проверить запуск сервиса без загрузки данных.
    return {"status": "ok"}


def uploaded_rows(file: UploadFile):
    extension = Path(file.filename or "").suffix.lower()
    readers = {".csv": iter_csv_rows, ".xlsx": iter_xlsx_rows}
    read_rows = readers.get(extension)
    if read_rows is None:
        raise HTTPException(415, "Загрузи файл с расширением .csv или .xlsx.")

    try:
        with closing(read_rows(file.file)) as rows:
            yield from rows
    except (csv.Error, InvalidFileException, BadZipFile, ParseError, KeyError, OSError, ValueError):
        raise HTTPException(422, "Не удалось прочитать файл. Проверь его формат и содержимое.") from None


@app.post("/preview", summary="Посмотреть первые строки таблицы")
def preview(file: UploadFile):
    with closing(uploaded_rows(file)) as rows:
        columns = next(rows, None)
        if not columns or all(value is None or value == "" for value in columns):
            raise HTTPException(422, "В первой строке должны быть названия столбцов.")

        # Берём только пять строк после заголовка.
        return {"columns": columns, "rows": list(islice(rows, 5))}


def read_cleaned_table(file: UploadFile) -> CleanedTable:
    try:
        with closing(uploaded_rows(file)) as rows:
            return clean_table(rows)
    except TableHeaderError as error:
        raise HTTPException(422, str(error)) from error


@app.post("/clean", summary="Очистить таблицу и собрать отчёт об ошибках")
def clean(file: UploadFile, download_errors: bool = False):
    result = read_cleaned_table(file)
    if download_errors:
        return JSONResponse(
            result["errors"],
            headers={"Content-Disposition": 'attachment; filename="row-errors.json"'},
        )
    return result


@app.post("/passport", summary="Рассчитать экономический паспорт региона")
def passport(file: UploadFile, region: Annotated[str, Form()]):
    region_name = normalize_region(region)
    if region_name is None:
        raise HTTPException(422, "Укажи название региона из справочника.")

    table = read_cleaned_table(file)
    indicators = build_passport(table["records"], region_name)
    if not indicators:
        raise HTTPException(
            404,
            {"message": f"В таблице нет корректных строк для региона «{region_name}».", "errors": table["errors"]},
        )
    return {"region": region_name, "indicators": indicators, "errors": table["errors"]}

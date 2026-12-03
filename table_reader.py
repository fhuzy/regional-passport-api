import csv
from codecs import getincrementaldecoder
from collections.abc import Generator, Sequence
from io import TextIOWrapper
from typing import BinaryIO

from openpyxl import load_workbook


def iter_csv_rows(file: BinaryIO) -> Generator[Sequence[object], None, None]:
    # По началу файла определяем кодировку и разделитель.
    sample = file.read(4096)
    encoding = "utf-8-sig"
    try:
        sample_text = getincrementaldecoder(encoding)().decode(sample)
    except UnicodeDecodeError:
        encoding = "cp1251"
        sample_text = sample.decode(encoding)

    sniffer = csv.Sniffer()
    try:
        dialect = sniffer.sniff(sample_text, delimiters=",;\t")
    except csv.Error:
        # Строки разной длины могут помешать определить формат по всему образцу.
        first_line = next((line for line in sample_text.splitlines() if line.strip()), "")
        try:
            dialect = sniffer.sniff(first_line, delimiters=",;\t")
        except csv.Error:
            dialect = "excel"

    file.seek(0)
    text = TextIOWrapper(file, encoding=encoding, newline="")
    try:
        yield from csv.reader(text, dialect, strict=True)
    finally:
        # Загрузку закроет FastAPI. Здесь снимаем только текстовую обёртку.
        text.detach()


def iter_xlsx_rows(file: BinaryIO) -> Generator[Sequence[object], None, None]:
    workbook = load_workbook(file, read_only=True, data_only=True, keep_links=False)
    try:
        sheets = workbook.worksheets
        if not sheets:
            raise ValueError("В книге нет листов с таблицами")

        # В режиме read_only openpyxl читает лист по мере обхода строк.
        yield from sheets[0].iter_rows(values_only=True)
    finally:
        workbook.close()

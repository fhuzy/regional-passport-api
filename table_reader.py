import csv
from codecs import getincrementaldecoder
from collections.abc import Generator, Sequence
from io import TextIOWrapper
from itertools import islice
from typing import BinaryIO

from openpyxl import load_workbook


def delimiter_at_header(text: TextIOWrapper, header_row: int, fallback: str) -> str:
    # Служебные строки могут не содержать разделителей. Проверяем сам заголовок.
    best_delimiter = fallback
    best_width = 0
    for delimiter in dict.fromkeys((fallback, ",", ";", "\t")):
        text.seek(0)
        reader = csv.reader(text, delimiter=delimiter, strict=True)
        try:
            header = next(islice(reader, header_row - 1, None), ())
        except csv.Error:
            continue
        if len(header) > best_width:
            best_delimiter, best_width = delimiter, len(header)
    return best_delimiter


def iter_csv_rows(file: BinaryIO, *, header_row: int = 1) -> Generator[Sequence[object], None, None]:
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
            dialect = csv.get_dialect("excel")

    file.seek(0)
    text = TextIOWrapper(file, encoding=encoding, newline="")
    try:
        delimiter = dialect.delimiter
        if header_row > 1:
            delimiter = delimiter_at_header(text, header_row, delimiter)
            text.seek(0)
        reader = csv.reader(text, dialect, delimiter=delimiter, strict=True)
        yield from islice(reader, header_row - 1, None)
    finally:
        # Загрузку закроет FastAPI. Здесь снимаем только текстовую обёртку.
        text.detach()


def iter_xlsx_rows(file: BinaryIO, *, header_row: int = 1) -> Generator[Sequence[object], None, None]:
    workbook = load_workbook(file, read_only=True, data_only=True, keep_links=False)
    try:
        sheets = workbook.worksheets
        if not sheets:
            raise ValueError("В книге нет листов с таблицами")

        # В режиме read_only openpyxl читает лист по мере обхода строк.
        yield from sheets[0].iter_rows(min_row=header_row, values_only=True)
    finally:
        workbook.close()

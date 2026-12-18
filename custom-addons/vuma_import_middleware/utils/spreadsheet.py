# -*- coding: utf-8 -*-
"""Reading .xls / .xlsx / .csv files, finding the header row, iterating data.

The reader is a generator end-to-end so a 50 000-row export never has to sit
in memory as a whole: the upload pass counts rows and keeps a five-row
preview, the commit pass streams rows straight into the upsert chunks.
"""
import csv
import io
import itertools
import math
import re
from datetime import date, datetime

from .transform import ALL_ANCHORS, normalize

MAX_FILE_BYTES = 20 * 1024 * 1024     # 20 MB
MAX_ROWS = 50000
HEADER_SCAN_ROWS = 30
PREVIEW_ROWS = 5
ACCEPTED_EXTENSIONS = ('xls', 'xlsx', 'csv')


# --------------------------------------------------------------------------- #
# Format detection
# --------------------------------------------------------------------------- #


def extension_of(filename):
    name = (filename or '').strip()
    if '.' not in name:
        return ''
    return name.rsplit('.', 1)[-1].lower()


def check_filename(filename):
    """Raise ValueError unless the file is a spreadsheet we accept."""
    ext = extension_of(filename)
    if ext not in ACCEPTED_EXTENSIONS:
        raise ValueError(
            'Only spreadsheet files are accepted (.xls, .xlsx, .csv), got "%s".'
            % (filename or 'no file name'))
    return ext


def detect_format(data, filename):
    """Parser to use: decided by magic bytes first, extension second."""
    ext = check_filename(filename)
    if data[:2] == b'PK':
        return 'xlsx'
    if data[:8] == b'\xD0\xCF\x11\xE0\xA1\xB1\x1A\xE1':
        return 'xls'
    if ext in ('xls', 'xlsx'):
        raise ValueError('"%s" is not a valid Excel file.' % filename)
    return 'csv'


# --------------------------------------------------------------------------- #
# Row streaming
# --------------------------------------------------------------------------- #


def read_rows(data, filename):
    """Yield ``(row_number, cells)`` for every row of the first sheet."""
    fmt = detect_format(data, filename)
    if fmt == 'xlsx':
        yield from _read_xlsx(data)
    elif fmt == 'xls':
        yield from _read_xls(data)
    else:
        yield from _read_csv(data)


def _read_xlsx(data):
    import openpyxl
    workbook = openpyxl.load_workbook(
        io.BytesIO(data), read_only=True, data_only=True)
    try:
        sheet = workbook.worksheets[0]
        for number, row in enumerate(sheet.iter_rows(values_only=True), start=1):
            yield number, list(row)
    finally:
        workbook.close()


def _read_xls(data):
    import xlrd
    book = xlrd.open_workbook(file_contents=data)
    sheet = book.sheet_by_index(0)
    for index in range(sheet.nrows):
        yield index + 1, sheet.row_values(index)


def _read_csv(data):
    text = _decode(data)
    delimiter = _sniff_delimiter(text)
    reader = csv.reader(io.StringIO(text), delimiter=delimiter)
    for number, row in enumerate(reader, start=1):
        yield number, row


def _decode(data):
    for encoding in ('utf-8-sig', 'cp1252', 'latin-1'):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    return data.decode('utf-8', errors='replace')


def _sniff_delimiter(text):
    sample = text[:8192]
    try:
        return csv.Sniffer().sniff(sample, delimiters=',;\t|').delimiter
    except csv.Error:
        pass
    first_line = sample.splitlines()[0] if sample else ''
    candidates = [delimiter for delimiter in ',;\t|' if delimiter in first_line]
    if candidates:
        return max(candidates, key=first_line.count)
    return ','


# --------------------------------------------------------------------------- #
# Header detection
# --------------------------------------------------------------------------- #


def is_blank(value):
    if value is None:
        return True
    if isinstance(value, str) and not value.strip():
        return True
    return False


def find_header_row(rows):
    """Return ``(row_number, cells)`` for the header row.

    *rows* covers the top of the sheet.  The row holding the most anchor
    words (Product Code, Account Name, Description, ...) wins; without
    anchors we fall back to the first wide row of plain text — titles are
    usually a single cell, so they lose.
    """
    if not rows:
        raise ValueError('The file is empty.')
    best = None
    for row_number, cells in rows:
        filled = [cell for cell in cells if not is_blank(cell)]
        if len(filled) < 2:
            continue
        hits = sum(1 for cell in filled if normalize(cell) in ALL_ANCHORS)
        if hits and (best is None or hits > best[0]):
            best = (hits, row_number, cells)
    if best:
        return best[1], best[2]
    for row_number, cells in rows:
        filled = [cell for cell in cells if not is_blank(cell)]
        if len(filled) >= 3 and all(isinstance(cell, str) for cell in filled):
            return row_number, cells
    for row_number, cells in rows:
        if sum(1 for cell in cells if not is_blank(cell)) >= 2:
            return row_number, cells
    for row_number, cells in rows:
        if any(not is_blank(cell) for cell in cells):
            return row_number, cells
    raise ValueError('No data found in the file.')


def build_headers(cells):
    """Turn the header row into unique, non-empty column names.

    Trailing empty cells (spreadsheet formatting) are dropped, interior
    gaps become ``Column N`` and duplicates get a ``(2)`` suffix so every
    column stays addressable as a mapping key.
    """
    values = list(cells)
    while values and is_blank(values[-1]):
        values.pop()
    headers = []
    used = set()
    for index, value in enumerate(values):
        name = '' if value is None else str(value).strip()
        name = re.sub(r'\s+', ' ', name)
        if not name:
            name = 'Column %d' % (index + 1)
        base = name
        suffix = 1
        while name in used:
            suffix += 1
            name = '%s (%d)' % (base, suffix)
        used.add(name)
        headers.append(name)
    if not headers:
        raise ValueError('The header row has no columns.')
    return headers


def row_values(cells, headers):
    """Align a raw row to *headers*; blank cells become None."""
    values = []
    for index in range(len(headers)):
        value = cells[index] if index < len(cells) else None
        values.append(None if is_blank(value) else value)
    return values


def fmt_cell(value):
    """Compact string used for the sample values shown in the mapper."""
    if value is None:
        return ''
    if isinstance(value, bool):
        return 'Yes' if value else 'No'
    if isinstance(value, datetime):
        return value.strftime('%Y-%m-%d %H:%M')
    if isinstance(value, date):
        return value.strftime('%Y-%m-%d')
    if isinstance(value, float) and math.isfinite(value):
        if value == int(value) and abs(value) < 1e15:
            return str(int(value))
        return str(value)
    return str(value)


# --------------------------------------------------------------------------- #
# Whole-file parse (upload pass)
# --------------------------------------------------------------------------- #


def parse_file(data, filename):
    """Detect header row + schema inputs in a single streaming pass.

    Returns a dict with ``header_row``, ``headers``, ``row_count``,
    ``preview`` (first rows as value lists) and ``samples`` (first
    non-empty value per column).
    """
    check_filename(filename)
    stream = read_rows(data, filename)
    scan = []
    for _ in range(HEADER_SCAN_ROWS):
        try:
            scan.append(next(stream))
        except StopIteration:
            break
    if not scan:
        raise ValueError('The file is empty.')
    header_number, header_cells = find_header_row(scan)
    headers = build_headers(header_cells)
    header_index = next(
        index for index, (number, _cells) in enumerate(scan)
        if number == header_number)
    remaining = itertools.chain(scan[header_index + 1:], stream)

    row_count = 0
    preview = []
    samples = {}
    for _row_number, cells in remaining:
        if all(is_blank(cell) for cell in cells):
            continue
        row_count += 1
        if row_count > MAX_ROWS:
            raise ValueError(
                'The file has more than %d rows — split it into smaller '
                'files before importing.' % MAX_ROWS)
        if len(preview) < PREVIEW_ROWS:
            values = row_values(cells, headers)
            preview.append(values)
            for index, name in enumerate(headers):
                if name not in samples and not is_blank(values[index]):
                    samples[name] = fmt_cell(values[index])
    if not row_count:
        raise ValueError(
            'No data rows found below the header row (row %d).' % header_number)
    return {
        'header_row': header_number,
        'headers': headers,
        'row_count': row_count,
        'preview': preview,
        'samples': samples,
    }


def iter_data_rows(data, filename, header_row, headers):
    """Yield ``(row_number, values)`` for every data row under the header."""
    for row_number, cells in read_rows(data, filename):
        if row_number <= header_row:
            continue
        if all(is_blank(cell) for cell in cells):
            continue
        yield row_number, row_values(cells, headers)

"""Locate sales headers consistently for preview, validation and import."""
import csv
import re
from itertools import islice
from pathlib import Path

from app.services.overseas_templates import header_key

MAX_REPORT_HEADER_ROW = 20
AMAZON_REPORT_FIELDS = {
    "ASIN", "产品名称", "URL", "Listing月销量", "Listing月销额", "实际价格",
}


def is_amazon_file(file_path):
    """Only unambiguous Amazon filenames opt in; other sales paths stay legacy."""
    from app.services.filename_metadata import PLATFORM_ALIASES
    aliases = {**PLATFORM_ALIASES, 'jd': 'jd', '京东': 'jd', 'tmall': 'tmall',
               '天猫': 'tmall', 'taobao': 'taobao', '淘宝': 'taobao',
               'douyin': 'douyin', '抖音': 'douyin', 'suning': 'suning', '苏宁': 'suning'}
    platforms = {aliases[token.lower()] for token in re.split(r'[_\-\s]+', Path(file_path).stem)
                 if token.lower() in aliases}
    return platforms == {'amazon'}


def _amazon_header(row):
    return {header_key(field) for field in AMAZON_REPORT_FIELDS} <= {
        header_key(str(value)) for value in row if value is not None
    }


def _sales_header(rows):
    first = next(rows, ())
    # Existing first-row exports remain valid, even if later data resembles headers.
    if _amazon_header(first):
        return 1, first
    nonempty = [str(value).strip() for value in first if value is not None and str(value).strip()]
    dashboard = len(nonempty) == 1 and "产品看板导出" in nonempty[0]
    # Other Amazon exports use row four without a particular title or preamble.
    # Check its full signature so unrelated custom imports retain row one.
    limit = MAX_REPORT_HEADER_ROW if dashboard else 4
    for number, row in enumerate(islice(rows, limit - 1), start=2):
        if (dashboard or number == 4) and _amazon_header(row):
            return number, row
    if dashboard:
        raise ValueError("亚马逊产品看板导出的前20行未找到完整表头，请检查ASIN、产品名称、URL、Listing月销量、Listing月销额及实际价格列")
    return 1, first


def sales_header(sheet):
    """Return (1-based row, values) from the first XLSX sheet.

    Some reports declare A1:A1 despite containing a full product table.
    Never use the active sheet, which may be a trend sheet.
    """
    sheet.reset_dimensions()
    rows = sheet.iter_rows(values_only=True)
    try:
        return _sales_header(rows)
    finally:
        rows.close()


def tabular_sales_header(file_path, *, encoding=None):
    """Apply the same rule to CSV records (including blanks) and legacy XLS."""
    path = Path(file_path)
    if path.suffix.lower() == '.csv':
        with path.open(encoding=encoding or 'utf-8-sig', newline='') as file:
            return _sales_header(iter(csv.reader(file)))
    import pandas as pd
    frame = pd.read_excel(path, sheet_name=0, header=None, nrows=MAX_REPORT_HEADER_ROW, dtype=object)
    # Strip padding created by pandas when preamble and table widths differ.
    rows = []
    for row in frame.where(frame.notna(), None).itertuples(index=False, name=None):
        values = list(row)
        while values and values[-1] is None:
            values.pop()
        rows.append(values)
    return _sales_header(iter(rows))

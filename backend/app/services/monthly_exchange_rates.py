"""Validated, atomic monthly FX imports. Original sales values are never rewritten."""
from __future__ import annotations

from decimal import Decimal, InvalidOperation
from datetime import datetime
from io import BytesIO
import re
from zipfile import ZipFile

from openpyxl import load_workbook
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.orm import Session

from app.models.schemas import Country, MonthlyExchangeRate

HEADERS = ['平台', '月', '国家/地区', '换成美金汇率', '换成人民币汇率']
PLATFORMS = {'亚马逊': 'amazon', 'amazon': 'amazon', 'amz': 'amazon',
             '虾皮': 'shopee', '西皮': 'shopee', 'shopee': 'shopee',
             'tk': 'tiktok', 'tt': 'tiktok', 'tiktok': 'tiktok'}
MAX_BYTES = 5 * 1024 * 1024
MAX_ROWS = 10000


class RateImportConflict(ValueError):
    """A competing database transaction won; the whole file must be retried."""


def normalize_platform(value) -> str:
    text = str(value or '').strip().lower()
    return PLATFORMS.get(text, text)


def validate_month(value) -> int:
    text = str(value or '').strip()
    if text.endswith('.0'):
        text = text[:-2]
    if not re.fullmatch(r'[1-9]\d{3}(0[1-9]|1[0-2])', text):
        raise ValueError('月须为有效YYYYMM，如202612；月份只能为01至12')
    return int(text)


def validate_rate(value) -> Decimal:
    try:
        if isinstance(value, bool):
            raise ValueError('汇率须为正数')
        rate = Decimal(str(value).strip())
        if not rate.is_finite() or rate <= 0 or rate >= Decimal('10000000000'):
            raise ValueError('汇率须大于0且小于10000000000')
        if rate != rate.quantize(Decimal('.00000001')):
            raise ValueError('汇率最多保留8位小数')
        return rate
    except (InvalidOperation, TypeError):
        raise ValueError('汇率须为有效正数') from None


def parse_workbook(content: bytes, db: Session) -> list[dict]:
    if len(content) > MAX_BYTES:
        raise ValueError('文件不能超过5MB')
    try:
        with ZipFile(BytesIO(content)) as archive:
            if sum(item.file_size for item in archive.infolist()) > 50 * 1024 * 1024:
                raise ValueError('Excel解压后不能超过50MB')
        workbook = load_workbook(BytesIO(content), read_only=True, data_only=False)
    except Exception as exc:
        # openpyxl raises multiple XML/format exceptions for malformed workbooks.
        if isinstance(exc, ValueError) and str(exc) == 'Excel解压后不能超过50MB':
            raise
        raise ValueError('无法读取Excel，请上传有效的.xlsx文件') from None
    try:
        if len(workbook.worksheets) != 1:
            raise ValueError('请仅保留一个汇率工作表')
        sheet = workbook.worksheets[0]
        sheet.reset_dimensions()
        rows = sheet.iter_rows(values_only=True)
        header = [str(value or '').strip() for value in next(rows, ())]
        while header and not header[-1]:
            header.pop()
        if header != HEADERS:
            raise ValueError('表头须依次为：' + '、'.join(HEADERS))
        countries = {}
        for country in db.query(Country).all():
            for key in (country.code, country.name_cn, country.name_en):
                if key:
                    normalized = key.strip().casefold()
                    countries.setdefault(normalized, []).append(country)
        result, keys = [], set()
        for number, row in enumerate(rows, 2):
            if number > MAX_ROWS + 1:
                raise ValueError('每次最多上传10000行，请拆分文件')
            if all(value is None or str(value).strip() == '' for value in row):
                continue
            try:
                if len(row) > 5 and any(value is not None and str(value).strip() for value in row[5:]):
                    raise ValueError('存在多余数据列')
                values = list(row[:5]) + [None] * max(0, 5 - len(row))
                platform = normalize_platform(values[0])
                if platform not in {'amazon', 'shopee', 'tiktok'}:
                    raise ValueError('平台仅支持亚马逊/amazon、虾皮/shopee、TK/tiktok')
                month = validate_month(values[1])
                matches = {c.code: c for c in countries.get(str(values[2] or '').strip().casefold(), [])}
                if len(matches) != 1:
                    raise ValueError('国家/地区须为已配置的唯一国家码或名称')
                country = next(iter(matches.values()))
                if not country.is_active or country.region != 'overseas' or country.code == 'CN':
                    raise ValueError('国家/地区须为已启用的海外国家')
                key = (platform, country.code, month)
                if key in keys:
                    raise ValueError('同一文件的平台、国家、月份不能重复')
                keys.add(key)
                result.append(dict(platform=platform, country_code=country.code, month=month,
                                   currency_code=country.currency_code,
                                   rate_to_usd=validate_rate(values[3]), rate_to_cny=validate_rate(values[4])))
            except ValueError as exc:
                raise ValueError(f'第{number}行：{exc}') from None
        if not result:
            raise ValueError('文件中没有汇率数据')
        return result
    finally:
        workbook.close()


def import_rates(db: Session, rows: list[dict], operator: str) -> dict:
    inserted = updated = 0
    try:
        # One transaction; serial updates use a row lock. Unique key rejects insert races.
        for values in rows:
            key = {field: values[field] for field in ('platform', 'country_code', 'month')}
            record = db.query(MonthlyExchangeRate).filter_by(**key).with_for_update().first()
            if record is None:
                record = MonthlyExchangeRate(**values, operator=operator)
                db.add(record)
                inserted += 1
            else:
                for field in ('rate_to_cny', 'rate_to_usd', 'currency_code'):
                    setattr(record, field, values[field])
                record.operator = operator
                record.updated_at = datetime.utcnow()
                updated += 1
        db.commit()
    except IntegrityError:
        db.rollback()
        raise RateImportConflict('汇率已被其他操作更新，请刷新后重新上传') from None
    except OperationalError as exc:
        db.rollback()
        code = getattr(exc.orig, 'args', (None,))[0]
        if code in (1205, 1213) or 'database is locked' in str(exc.orig).lower():
            raise RateImportConflict('汇率正被其他操作更新，请稍后重新上传') from None
        raise
    return {'inserted': inserted, 'updated': updated, 'total': len(rows)}

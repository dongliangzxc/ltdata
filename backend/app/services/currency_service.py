"""Country and exchange-rate helpers shared by upload, clean and match APIs."""
from __future__ import annotations

from typing import Any, Optional
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

from sqlalchemy import and_, func
from sqlalchemy.orm import Session

from app.models.schemas import Country, ExchangeRate, MonthlyExchangeRate

CNY_COUNTRY_CODE = "CN"
CNY_CURRENCY_CODE = "CNY"


def get_country(db: Session, country_code: str | None) -> Country | None:
    if not country_code:
        return None
    return db.query(Country).filter(Country.code == country_code).first()


def list_active_countries(db: Session) -> list[Country]:
    return (
        db.query(Country)
        .filter(Country.is_active == 1)
        .order_by(Country.sort_order, Country.code)
        .all()
    )


def build_rate_map(db: Session) -> dict[str, dict[str, Any]]:
    """Return legacy country keys plus latest monthly platform:country keys.

    CN is always available with a rate of 1.  Countries without a configured
    rate are omitted, so callers can render an explicit "未配置汇率" state.
    """
    rates: dict[str, dict[str, Any]] = {
        CNY_COUNTRY_CODE: {
            "currency_code": CNY_CURRENCY_CODE,
            "rate_to_cny": 1.0,
        }
    }
    rows = (
        db.query(ExchangeRate, Country)
        .join(Country, Country.code == ExchangeRate.country_code)
        .filter(Country.is_active == 1)
        .all()
    )
    for rate, country in rows:
        rates[country.code] = {
            "currency_code": rate.currency_code or country.currency_code,
            "rate_to_cny": float(rate.rate_to_cny),
        }
    latest = (db.query(MonthlyExchangeRate.platform.label('platform'),
                       MonthlyExchangeRate.country_code.label('country_code'),
                       func.max(MonthlyExchangeRate.month).label('month'))
              .group_by(MonthlyExchangeRate.platform, MonthlyExchangeRate.country_code).subquery())
    monthly = (db.query(MonthlyExchangeRate, Country)
               .join(latest, and_(MonthlyExchangeRate.platform == latest.c.platform,
                                  MonthlyExchangeRate.country_code == latest.c.country_code,
                                  MonthlyExchangeRate.month == latest.c.month))
               .join(Country, Country.code == MonthlyExchangeRate.country_code)
               .filter(Country.is_active == 1).all())
    for rate, country in monthly:
        key = rate_key(rate.platform, country.code)
        if key not in rates:
            rates[key] = {
                "currency_code": rate.currency_code,
                "rate_to_cny": float(rate.rate_to_cny),
                "rate_to_usd": float(rate.rate_to_usd),
                "rate_month": rate.month,
                "rate_source": "monthly",
                "platform": rate.platform,
                "country_code": country.code,
            }
    return rates


def build_rate_options(db: Session) -> list[dict[str, Any]]:
    """Return display-currency options, including CN/CNY at rate 1."""
    countries = list_active_countries(db)
    rates = build_rate_map(db)
    country_map = {country.code: country for country in countries}
    options = []
    for key, info in rates.items():
        code = info.get("country_code", key)
        country = country_map.get(code)
        if country is None:
            continue
        options.append({**info, "country_code": code, "country_name": country.name_cn,
                        "currency_symbol": country.currency_symbol})
    return options


def resolve_rate(db: Session, country_code: str | None, platform: str | None = None) -> tuple[str | None, float | None]:
    """Resolve monthly rate for a platform, or compatible legacy country rate."""
    info = rate_for(build_rate_map(db), country_code, platform)
    country = get_country(db, country_code)
    return info.get('currency_code') or (country.currency_code if country else None), info.get('rate_to_cny')


def amount_to_cny(amount: Any, rate: float | None) -> Optional[float]:
    if amount is None or rate is None:
        return None
    try:
        value = Decimal(str(amount)) * Decimal(str(rate))
        if not value.is_finite():
            return None
        return float(value.quantize(Decimal('0.01'), rounding=ROUND_HALF_UP))
    except (TypeError, ValueError, OverflowError, InvalidOperation):
        return None


def row_currency_payload(db: Session, country_code: str | None, rate_map: dict[str, dict[str, Any]] | None = None, platform: str | None = None) -> dict[str, Any]:
    """Currency metadata, using the same lookup as all monetary conversions."""
    info = rate_for(rate_map if rate_map is not None else build_rate_map(db), country_code, platform)
    return {"country_code": country_code, "currency_code": info.get('currency_code'),
            "exchange_rate": info.get('rate_to_cny'), "exchange_rate_usd": info.get('rate_to_usd'),
            "exchange_rate_month": info.get('rate_month')}


def rate_key(platform: str | None, country_code: str | None) -> str:
    from app.services.monthly_exchange_rates import normalize_platform
    return f"{normalize_platform(platform)}:{country_code or ''}"


def rate_for(rates: dict, country_code: str | None, platform: str | None = None) -> dict:
    """Exact platform/country monthly rate, then explicit legacy country fallback."""
    if country_code == 'CN':
        return rates.get('CN', {})
    return rates.get(rate_key(platform, country_code)) or rates.get(country_code or '', {})


def currency_amounts(row, rates: dict, adjusted_price=None) -> dict:
    country = getattr(row, 'country_code', None)
    info = rate_for(rates, country, getattr(row, 'platform', None))
    cny_rate = info.get('rate_to_cny')
    usd_rate = info.get('rate_to_usd')
    # Historical country rates can still convert USD through the configured US rate.
    if usd_rate is None and cny_rate is not None:
        target = rate_for(rates, 'US', getattr(row, 'platform', None)).get('rate_to_cny')
        usd_rate = cny_rate / target if target else None
    result = {'currency_code': info.get('currency_code'), 'exchange_rate': cny_rate,
              'exchange_rate_usd': usd_rate, 'exchange_rate_month': info.get('rate_month'),
              'exchange_rate_source': info.get('rate_source', 'legacy' if info else None)}
    for field in ('price', 'ref_price', 'sales_amount'):
        result[field + '_cny'] = amount_to_cny(getattr(row, field, None), cny_rate)
        result[field + '_usd'] = amount_to_cny(getattr(row, field, None), usd_rate)
    result['adjusted_price_cny'] = amount_to_cny(adjusted_price, cny_rate)
    result['adjusted_price_usd'] = amount_to_cny(adjusted_price, usd_rate)
    return result

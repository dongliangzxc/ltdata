"""Read-only month comparison helpers for dispatch rule coverage."""

CHANGE_THRESHOLD = 0.30


def previous_month(month: int, offset: int = 1) -> int:
    year, local_month = divmod(month, 100)
    year, index = divmod(year * 12 + local_month - 1 - offset, 12)
    return year * 100 + index + 1


def change_ratio(current: int, previous: int | None) -> float | None:
    # Missing source data and a zero baseline cannot yield a percentage.
    if previous in (None, 0):
        return None
    return (current - previous) / abs(previous)


def monthly_summaries(months, selected_months, source_months, totals):
    result = []
    for month in sorted(months, reverse=True):
        count, sales = totals.get(month, (0, 0))
        has_source = month in source_months
        prior = previous_month(month)
        has_previous = prior in source_months
        prior_count, prior_sales = totals.get(prior, (0, 0))
        count_change = change_ratio(count, prior_count) if has_source and has_previous else None
        sales_change = change_ratio(sales, prior_sales) if has_source and has_previous else None
        result.append({
            "month": month,
            "is_selected": month in selected_months,
            "has_source": has_source,
            "assigned_count": count,
            "sales_qty": sales,
            "previous_month": prior,
            "has_previous_source": has_previous,
            "previous_assigned_count": prior_count if has_previous else None,
            "previous_sales_qty": prior_sales if has_previous else None,
            "count_change_ratio": count_change,
            "sales_change_ratio": sales_change,
            "count_large_change": has_source and (
                count_change is not None and abs(count_change) >= CHANGE_THRESHOLD
                or has_previous and prior_count == 0 and count != 0
            ),
            "sales_large_change": has_source and (
                sales_change is not None and abs(sales_change) >= CHANGE_THRESHOLD
                or has_previous and prior_sales == 0 and sales != 0
            ),
        })
    return result

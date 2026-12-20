"""Bounded reads and Excel output for one atomic model-review batch."""
import hashlib
import json
from collections import Counter
from tempfile import SpooledTemporaryFile

from fastapi import HTTPException
from openpyxl import Workbook

from app.models.schemas import MatchResult, ModelRecord, RawDataRecord
from app.services.model_review import MODEL_PENDING, model_spec_states, row_version, spec_versions

PAGE_SIZE = 500
SHEET_DATA_ROWS = 1_048_575  # Reserve the first row for column names.


def chunks(values):
    for start in range(0, len(values), PAGE_SIZE):
        yield values[start:start + PAGE_SIZE]


def excel_text(value):
    if isinstance(value, str) and value.lstrip().startswith(("=", "+", "-", "@")):
        return "'" + value
    return value


class SheetWriter:
    def __init__(self, book, title, headers):
        self.book, self.title, self.headers = book, title, headers
        self.count = 0

    def append(self, values):
        number, index = divmod(self.count, SHEET_DATA_ROWS)
        if index == 0:
            self.sheet = self.book.create_sheet(self.title if not number else f"{self.title}_{number + 1}")
            self.sheet.append(self.headers)
        self.sheet.append([excel_text(value) for value in values])
        self.count += 1


def export_ids(query, selection):
    """Resolve the submitted scope under lock, without a page-sized OR expression."""
    q = query.filter(MatchResult.match_status == MODEL_PENDING).with_entities(MatchResult.id, MatchResult.model_id)
    requested = {g.key: g.count for g in selection.groups}
    if any(g.status != MODEL_PENDING for g in selection.groups):
        raise HTTPException(409, "所选数据的状态不支持此操作，请刷新")
    ids = []
    counts = Counter()
    for keys in ([None] if selection.all_matching else chunks(list(requested))):
        scope = q if keys is None else q.filter(MatchResult.model_id.in_(keys))
        last_id = 0
        while True:
            rows = scope.filter(MatchResult.id > last_id).order_by(MatchResult.id).limit(PAGE_SIZE).with_for_update().all()
            if not rows:
                break
            ids.extend(row.id for row in rows)
            counts.update(row.model_id for row in rows)
            last_id = rows[-1].id
            if len(rows) < PAGE_SIZE:
                break
    if selection.all_matching:
        changed = len(ids) != selection.expected_count or len(counts) != selection.expected_groups
    else:
        changed = any(not counts[key] or (count is not None and counts[key] != count)
                      for key, count in requested.items())
    if not ids or changed:
        raise HTTPException(409, "所选组或商品数量已变化，请刷新后重试")
    return sorted(ids)


def read_part(db, job, ids):
    rows = db.query(MatchResult, RawDataRecord).join(RawDataRecord, RawDataRecord.id == MatchResult.raw_data_id).filter(
        MatchResult.clean_job_id == job.id, MatchResult.id.in_(ids),
        MatchResult.is_disabled == 0, MatchResult.match_status == MODEL_PENDING
    ).order_by(MatchResult.id).with_for_update().all()
    model_ids = {mr.model_id for mr, _ in rows}
    models = {m.id: m for m in db.query(ModelRecord).filter(
        ModelRecord.id.in_(model_ids), ModelRecord.status == "active",
        ModelRecord.category_code == (job.category_code or job.dispatch_category_code)).with_for_update()}
    if len(rows) != len(ids) or models.keys() != model_ids:
        raise HTTPException(409, "商品已变化、型号已停用或不属于当前品类，请刷新后重新导出")
    return rows, models, spec_versions(db, list(models.values()))


def part_version(rows, models, versions):
    # Store exact IDs plus one digest per page instead of a large JSON object per product.
    data = [[[*row_version(mr, raw), raw.price_raw] for mr, raw in rows],
            [(mid, models[mid].model_name, versions[mid]) for mid in sorted(models)]]
    return hashlib.sha256(json.dumps(data, ensure_ascii=False, default=str).encode()).hexdigest()


def build_review_book(db, job, ids):
    book = Workbook(write_only=True)
    detail = SheetWriter(book, "机型核对明细", ["记录ID", "商品ID", "商品名称", "商品链接", "平台", "月份", "月内周",
                                           "入库品牌", "产品系列", "型号", "型号名称", "销量", "价格"])
    summary = SheetWriter(book, "机型汇总", ["型号ID", "入库品牌", "产品系列", "型号", "关联商品条数", "销量", "缺失必填属性"])
    parts, totals = [], {}
    output = SpooledTemporaryFile(max_size=8 * 1024 * 1024)
    try:
        for page in chunks(ids):
            rows, models, versions = read_part(db, job, page)
            parts.append({"ids": page, "version": part_version(rows, models, versions)})
            new = [m for m in models.values() if m.id not in totals]
            states = model_spec_states(db, new)
            for m in new:
                totals[m.id] = [m.id, m.brand_code, m.series, m.model_code, 0, 0,
                                "、".join(states[m.id]["missing_required_specs"])]
            for mr, raw in rows:
                m = models[mr.model_id]
                detail.append([mr.id, raw.item_id, raw.item_name, raw.item_url, raw.platform, raw.month,
                               raw.week_of_month, m.brand_code, m.series, m.model_code, m.model_name,
                               raw.sales_qty, raw.price_raw or raw.price])
                totals[m.id][4] += 1
                totals[m.id][5] += raw.sales_qty or 0
        for mid in sorted(totals):
            summary.append(totals[mid])
        book.save(output)
        output.seek(0)
        return output, {"parts": parts, "count": len(ids)}
    except Exception:
        # Finalize openpyxl's temporary worksheet streams even on a stale later page.
        if book.worksheets and not all(s.closed for s in book.worksheets):
            book.save(output)
        output.close()
        raise


def verified_parts(db, job, snapshot):
    conflict = HTTPException(409, "导出后记录或型号已变化，请重新导出核对")
    if "parts" in snapshot:
        for part in snapshot["parts"]:
            rows, models, versions = read_part(db, job, part["ids"])
            if part_version(rows, models, versions) != part["version"]:
                raise conflict
            yield rows, models
    else:
        # Batches exported before the upgrade retain their per-row and per-model versions.
        for page in chunks(snapshot["rows"]):
            rows, models, versions = read_part(db, job, [s[0] for s in page])
            if [row_version(mr, raw) for mr, raw in rows] != page or any(
                    snapshot["models"].get(str(mid)) != version for mid, version in versions.items()):
                raise conflict
            yield rows, models

"""
型号匹配引擎

匹配流程为瀑布式降级：每条数据依次尝试各阶段，命中即停止，不再进入后续阶段。

  S0     ── URL精确匹配
           从宝贝链接提取 (platform, item_id)，查 item_url_mappings 表。
           人工维护的 URL→型号映射，置信度最高。命中 → url_matched。

  S0.1   ── 人工排除沉淀库沿用
           同品类内，命中 item_exclusions（优先 platform+item_id，回退规范化标题）
           的自动标记为 excluded（match_source=exclude_reuse），不再走后续阶段。
           URL 映射命中（S0）优先于此阶段。

  S0.2   ── 历史库匹配
           同样用 (platform, item_id)，查 historical_mappings 表（批量导入的历史对照）。
           命中 → matched。

  S0.5   ── 显式规则匹配
           按 priority 遍历 match_rules 表，对商品名做精确或包含匹配。
           适用于文本规律明显但 URL 不固定的商品（如套装、礼盒等）。
           命中 → matched。

  S1     ── brand_raw 缩窄候选
           用原始品牌字段 brand_raw 定位品牌（依次尝试：精确等于 brand_code →
           精确等于 brand_name → brand_code 包含于 brand_raw → brand_name 包含于 brand_raw），
           再在该品牌候选组内搜索商品名（model_code / model_name / alias）。
           标记 brand_identified=1。

  S2     ── 商品名里找 brand_code
           S1 品牌未识别时，扫描商品名，找哪个 brand_code 出现其中，
           再在对应品牌组内搜索型号。标记 brand_identified=1。

  S3     ── 商品名里找 brand_name
           S2 仍未命中，改用 brand_name（≥2字符）在商品名中匹配，逻辑同 S2。
           标记 brand_identified=1。

   S4     ── 全局长码兜底（仅限品牌完全未识别时）
            S1/S2/S3 均未识别出品牌，才触发此阶段。
            对所有 model_code ≥5 字符的型号，直接检查商品名是否包含该 model_code。
           不检查别名（别名较短，无品牌约束下容易误匹配）。

   S5     ── 白牌/公模归类（仅限启用的品类，且品牌/型号均未匹配时）
            按品类白牌规则把标题关键词映射到占位型号（如「入耳」→ 入耳式）。
            auto 模式直接记为 matched；suggest 模式只写候选，保留待确认。
            占位型号不会进入 S1-S4 候选，也不会作为 URL/历史库的品牌证据。

型号候选评分规则：多个候选均命中时，取 model_code 最长者（长码更精确，短码误匹配率高）。

text_only 状态：S1-S4 文本命中，但商品有 URL 且该 URL 不在 url_map 中。
  表示型号已找到，但 URL 映射尚未建立，需在"URL待审"页面人工确认；
  确认后自动写入 url_mappings，下次同款商品直接走 S0。

brand_identified 标记：S1/S2/S3 任意阶段识别到品牌即置 1，即使最终未找到型号（pending）。
  用于在匹配确认页过滤"未识别品牌"条目，辅助人工处理。

支持重复执行：每次运行先删除该 clean_job 的旧结果再重新写入。
"""
import logging
import time
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import datetime

from sqlalchemy import Select, and_, func, or_
from sqlalchemy.orm import Session
from app.services.history_identity import is_pending_model_value
from app.services.rawdata_cache import cached_value
from app.services.url_mapping_enablement import enabled_expression, mapping_priority, previous_month

# 月份版本及人工状态实时读取，避免独立worker沿用已覆盖或不存在的缓存版本。
_URL_MAP_BATCH_SIZE = 1000
from app.models.schemas import CleanedDataRecord, ModelRecord, ModelAlias, MatchResult, MatchResultAttr, MatchResultCandidate, MatchResultExtraValue, ItemUrlMapping, MatchRule, HistoricalMapping, CleanJobRecord, RawDataRecord, WhiteLabelPolicy, WhiteLabelRule
from app.utils.url_utils import extract_item_id
from app.utils.text_utils import title_key
from app.services.attribute_matcher import run_attribute_matching
from app.services.price_auditor import audit_price
from app.services.match_evidence import codes, compact, conflict
from app.services.monitor_evidence import check_monitor, code_index

logger = logging.getLogger(__name__)


@dataclass
class MatchContext:
    """匹配上下文：URL 映射、显式规则、品牌索引、别名等预加载结构，
    供整批 run_match 与单条 run_match_for_result 共用。"""
    job_category_code: str | None
    url_map: dict = field(default_factory=dict)
    url_brand_map: dict = field(default_factory=dict)
    valid_model_ids: set = field(default_factory=set)
    explicit_rules: list = field(default_factory=list)
    brand_code_index: dict = field(default_factory=dict)
    brand_name_index: dict = field(default_factory=dict)
    # 品牌码/品牌名的 1/2 字符前缀索引与顺序映射（S2/S3 提速：避免每行遍历全部品牌）
    brand_code_prefix: dict = field(default_factory=dict)
    brand_name_prefix: dict = field(default_factory=dict)
    brand_code_order: dict = field(default_factory=dict)
    brand_name_order: dict = field(default_factory=dict)
    # 长码型号的（型号码/型号名/别名）前缀索引与顺序映射（S4 提速）
    model_prefix: dict = field(default_factory=dict)
    long_code_model_order: dict = field(default_factory=dict)
    long_code_models: list = field(default_factory=list)
    alias_map: dict = field(default_factory=dict)
    reuse_models: dict = field(default_factory=dict)
    known_codes: set = field(default_factory=set)
    monitor_codes: dict = field(default_factory=dict)
    # 进入索引的全部有效型号（run_match 用于把这些只读对象移出会话）
    models: list = field(default_factory=list)
    brand_raw_cache: dict = field(default_factory=dict)
    exclusion_url_keys: set = field(default_factory=set)
    exclusion_name_keys: set = field(default_factory=set)
    url_reusable_model_ids: set = field(default_factory=set)
    # 历史库可复用型号：允许型号码为空的真实型号（历史库/人工确认可能只落到品牌级），
    # 但排除「待补」「待补型号」这类占位型号，避免把待补记录算成已匹配。
    history_reusable_model_ids: set = field(default_factory=set)
    # 历史库内存索引（run_match 预载，消除 _history_lookup 逐行 N+1 查询）：
    # None 表示未加载，_history_lookup 回退逐条查库。键为 (平台小写, 键值)。
    hist_item_id: dict | None = None
    hist_item_url: dict | None = None
    hist_item_name_norm: dict | None = None
    # 白牌/公模归类：品类策略、关键词规则和占位型号对象
    white_label_policy: WhiteLabelPolicy | None = None
    white_label_rules: list = field(default_factory=list)
    white_label_models: dict = field(default_factory=dict)


def _load_url_mapping_rows(db: Session, platform: str, item_ids: tuple[str, ...], month: int | None = None) -> tuple:
    """One bounded indexed read per platform batch; never cache mutable versions."""
    return tuple(tuple(row) for row in db.query(
        ItemUrlMapping.platform, ItemUrlMapping.item_id,
        ItemUrlMapping.model_id, ItemUrlMapping.brand_code,
    ).filter(
        ItemUrlMapping.platform == platform, ItemUrlMapping.item_id.in_(item_ids),
        enabled_expression(month, current_month_default=False),
    ).order_by(*mapping_priority(month)).all())


def _build_url_maps(
    db: Session, url_reusable_model_ids: set[int], url_keys: Iterable[tuple[str, str]],
    month: int | None = None,
) -> tuple[dict, dict]:
    """Read current eligible versions and choose one deterministic version per URL.

    Raw mappings are mutable across API and worker processes. Fetch only the
    requested keys and current month instead of retaining stale positive or
    negative cache entries. Other matching context caches remain unchanged.
    """
    url_map, url_brand_map = {}, {}
    by_platform: dict[str, set[str]] = {}
    for platform, item_id in url_keys:
        by_platform.setdefault(platform, set()).add(item_id)
    for platform in sorted(by_platform):
        item_ids = sorted(by_platform[platform])
        for start in range(0, len(item_ids), _URL_MAP_BATCH_SIZE):
            batch = tuple(item_ids[start:start + _URL_MAP_BATCH_SIZE])
            seen = set()
            for row_platform, item_id, model_id, brand_code in _load_url_mapping_rows(db, platform, batch, month):
                key = (row_platform, item_id)
                if key in seen:
                    continue
                seen.add(key)
                if model_id and model_id in url_reusable_model_ids:
                    url_map[key] = model_id
                elif brand_code:
                    url_brand_map[key] = brand_code
    return url_map, url_brand_map


def _load_match_context(
    db: Session, category_code: str | None, url_keys: Iterable[tuple[str, str]] = (),
    month: int | None = None,
) -> MatchContext:
    """加载给定品类下的匹配上下文；category_code=None 时不做品类过滤，
    保留 run_match 原有行为（全部有效型号进入 valid_model_ids）。"""
    ctx = MatchContext(job_category_code=category_code)

    # 白牌/公模策略：占位型号不能进入 S1-S4 自动候选，否则长型号码（如 SOUNDBAR）
    # 可能被真实商品标题误命中。
    white_label_model_ids: set[int] = set()
    if category_code:
        ctx.white_label_policy = (
            db.query(WhiteLabelPolicy)
            .filter(WhiteLabelPolicy.category_code == category_code)
            .first()
        )
        if ctx.white_label_policy is not None:
            ctx.white_label_rules = (
                db.query(WhiteLabelRule)
                .filter(
                    WhiteLabelRule.category_code == category_code,
                    WhiteLabelRule.is_active == 1,
                )
                .order_by(WhiteLabelRule.priority, WhiteLabelRule.id)
                .all()
            )
            white_label_model_ids = {rule.model_id for rule in ctx.white_label_rules}
            unmatched_model_id = ctx.white_label_policy.unmatched_model_id
            if unmatched_model_id:
                white_label_model_ids.add(unmatched_model_id)
            if white_label_model_ids:
                loaded = (
                    db.query(ModelRecord)
                    .filter(ModelRecord.id.in_(white_label_model_ids))
                    .all()
                )
                ctx.white_label_models = {m.id: m for m in loaded}

    model_query = db.query(ModelRecord)
    if category_code:
        model_query = model_query.filter(ModelRecord.category_code == category_code)
    model_rows = model_query.all()
    ctx.valid_model_ids = {
        m.id
        for m in model_rows
        if _is_valid_model(m) and m.id not in white_label_model_ids
    }
    # URL 映射可复用型号：本品类 active 且品牌非占位的型号即可被 URL 直接复用。
    # 「其他」是映射管理中明确维护的归类，精确链接命中时允许沿用（含待补型号）。
    # （type 允许为空——video_doorbell 等按品牌级归类的品类，人工确认往往落在
    # 型号码为空的占位型号上，若不放开则同链接已确认商品无法自动复用）。
    ctx.url_reusable_model_ids = {
        m.id
        for m in model_rows
        if m.status == "active" and (
            _norm(m.brand_code) == "其他" or not _is_generic_brand_code(m.brand_code)
        )
    }
    # 历史命中允许复用空型号码的真实型号（品牌级型号），但排除待补占位型号。
    ctx.history_reusable_model_ids = {
        m.id
        for m in model_rows
        if (
            m.status == "active"
            and not _is_generic_brand_code(m.brand_code)
            and not _is_pending_placeholder_model(m)
        )
    }

    ctx.url_map, ctx.url_brand_map = _build_url_maps(db, ctx.url_reusable_model_ids, url_keys, month)

    ctx.explicit_rules = (
        db.query(MatchRule)
        .filter(MatchRule.is_active == 1, MatchRule.model_id.in_(ctx.valid_model_ids))
        .order_by(MatchRule.priority)
        .all()
    )

    all_models = [m for m in model_rows if m.id in ctx.valid_model_ids]
    ctx.models = all_models

    for m in all_models:
        key = _norm(m.brand_code)
        if key:
            ctx.brand_code_index.setdefault(key, []).append(m)
    for m in all_models:
        key = _norm(m.brand_name)
        if len(key) >= 2:
            ctx.brand_name_index.setdefault(key, []).append(m)
    ctx.long_code_models = [m for m in all_models if len(_norm(m.model_code)) >= 5]

    # ── 前缀索引：把「每行遍历全部品牌/型号」剪枝为「只查文本中出现的前缀」──
    ctx.brand_code_order = {key: i for i, key in enumerate(ctx.brand_code_index)}
    for key in ctx.brand_code_index:
        for p in _key_prefixes(key):
            ctx.brand_code_prefix.setdefault(p, []).append(key)
    ctx.brand_name_order = {key: i for i, key in enumerate(ctx.brand_name_index)}
    for key in ctx.brand_name_index:
        for p in _key_prefixes(key):
            ctx.brand_name_prefix.setdefault(p, []).append(key)
    ctx.long_code_model_order = {m.id: i for i, m in enumerate(ctx.long_code_models)}
    for m in ctx.long_code_models:
        probe_keys = []
        mc = _norm(m.model_code)
        if mc:
            probe_keys.append(mc)
        mn = _norm(m.model_name) if m.model_name else None
        if mn and len(mn) >= 3:
            probe_keys.append(mn)
        for alias in ctx.alias_map.get(m.id, []):
            if alias and len(alias) >= 4:
                probe_keys.append(alias)
        for probe in probe_keys:
            for p in _key_prefixes(probe):
                ctx.model_prefix.setdefault(p, []).append(m)

    for a in db.query(ModelAlias).all():
        ctx.alias_map.setdefault(a.model_id, []).append(_norm(a.alias_code))

    brands = {}
    if category_code == "monitor":
        from app.models.schemas import BrandRecord
        brands = dict(db.query(BrandRecord.brand_code, BrandRecord.brand_name).all())
    for m in model_rows:
        if m.status != "active":
            continue
        ctx.reuse_models[m.id] = dict(model_code=m.model_code, model_name=m.model_name,
                                      brand=m.brand_name or brands.get(m.brand_code), brand_code=m.brand_code,
                                      aliases=ctx.alias_map.get(m.id, []))
        if category_code and category_code != "monitor" and m.category_code == category_code:
            ctx.known_codes.update(codes(m.model_code))
    if category_code == "monitor":
        ctx.monitor_codes = code_index(ctx.reuse_models.values())
        from app.models.schemas import ModelSpec
        for mid, name, value in db.query(ModelSpec.model_id, ModelSpec.spec_name, ModelSpec.spec_value).join(
                ModelRecord, ModelRecord.id == ModelSpec.model_id).filter(ModelRecord.category_code == category_code):
            if mid in ctx.reuse_models:
                ctx.reuse_models[mid].setdefault("specifications", {})[name] = value

    # 人工排除沉淀库：同品类内命中即自动沿用排除（S0.1）
    from app.services.exclusion_store import load_exclusion_index
    ctx.exclusion_url_keys, ctx.exclusion_name_keys = load_exclusion_index(db, category_code)

    return ctx


def _guard_reuse(ctx, row, result):
    model = ctx.reuse_models.get(result.model_id)
    if model:
        check = dict(model, specifications={**model.get("specifications", {}), **(result.task_specs or {})})
        if ctx.job_category_code == "monitor":
            known = ctx.monitor_codes.get(compact(model.get("brand_code")), ())
            reason = check_monitor(row.item_name, row.brand_raw, check, known).conflict
        else:
            reason = conflict(row.item_name, check, ctx.known_codes)
        if reason:
            result.match_status = "disputed"
            result.dispute_reason = "历史核验：" + reason[:450]
            return False
    return True


def _is_excluded(ctx: MatchContext, platform: str | None, item_id: str | None, item_name: str | None) -> bool:
    """S0.1：命中人工排除沉淀库（链接优先，标题兜底）。"""
    if not ctx.exclusion_url_keys and not ctx.exclusion_name_keys:
        return False
    if platform and item_id and (platform.lower(), item_id) in ctx.exclusion_url_keys:
        return True
    key = title_key(item_name)
    return bool(key) and key in ctx.exclusion_name_keys


def _norm(s: str | None) -> str:
    return (s or "").upper().strip()


def _is_placeholder_code(s: str | None) -> bool:
    value = _norm(s)
    return value == "" or set(value) == {"-"}


_GENERIC_BRAND_CODES = {
    "其他", "其他品牌", "无品牌", "未知品牌", "未知", "未识别品牌", "UNKNOWN", "OTHER",
}


def _is_generic_brand_code(s: str | None) -> bool:
    """品牌占位/通用品牌（不可作为自动复用型号）。"""
    return _is_placeholder_code(s) or _norm(s) in _GENERIC_BRAND_CODES


def _is_pending_placeholder_model(m: ModelRecord) -> bool:
    """历史导入生成的「待补」型号不是真实型号，不能算已匹配。"""
    code = _norm(m.model_code)
    name = _norm(m.model_name)
    dash_only = bool(code) and set(code) == {"-"}
    return (
        dash_only
        or is_pending_model_value(code)
        or name in {"待补", "待补型号"}
        or (not code and name == "无")
    )


def _is_valid_model(m: ModelRecord) -> bool:
    return not _is_placeholder_code(m.brand_code) and not _is_placeholder_code(m.model_code)


def _normalize_history_name(s: str | None) -> str:
    return " ".join((s or "").upper().split())


def _prior(row):
    month = row.month
    return previous_month(month) if month and 101 <= month <= 999912 and 1 <= month % 100 <= 12 else None


def _edit_key(row, month):
    """Never inherit an edit by title or across countries."""
    platform = (row.platform or "").lower()
    identity = ("id", row.item_id) if row.item_id else ("url", row.item_url)
    if not month or not platform or not identity[1]:
        return None
    return month, (row.country_code or "CN").upper(), platform, identity


def _previous_edits(db, ctx, rows):
    if not ctx.job_category_code:
        return {}
    keys = {_edit_key(r, _prior(r)) for r in rows} - {None}
    if not keys:
        return {}
    # Query once per task, without a process cache. Only explicit, still-confirmed
    # edits qualify. Inherited values do not recursively reach older months.
    prior = (db.query(RawDataRecord.month, RawDataRecord.country_code, RawDataRecord.platform,
                      RawDataRecord.item_id, RawDataRecord.item_url, MatchResult.model_id, MatchResult.task_specs)
             .select_from(MatchResult)
             .join(RawDataRecord, RawDataRecord.id == MatchResult.raw_data_id)
             .join(CleanJobRecord, CleanJobRecord.id == MatchResult.clean_job_id)
             .filter(MatchResult.match_source == "task_edit", MatchResult.match_status == "confirmed",
                     MatchResult.is_disabled == 0, RawDataRecord.month.in_({k[0] for k in keys}),
                     func.coalesce(CleanJobRecord.category_code, CleanJobRecord.dispatch_category_code)
                     == ctx.job_category_code)
             .order_by(MatchResult.reviewed_at.desc(), MatchResult.id.desc()))
    edits = {}
    for row in prior:
        key = _edit_key(row, row.month)
        if key in keys and row.model_id in ctx.url_reusable_model_ids:
            edits.setdefault(key, (row.model_id, row.task_specs))
    return edits


def _period_candidates(row):
    prior = _prior(row)
    if not prior:
        return []
    year, month_num = divmod(prior, 100)
    week = None if getattr(row, "week_of_month", 0) else getattr(row, "week", None)
    periods = [(year, month_num, None)]
    if week:
        periods.insert(0, (year, month_num, str(week)))
    return periods


def _apply_history_period(query, year: int | None, month_num: int | None, week: str | None):
    query = query.filter(HistoricalMapping.year == year, HistoricalMapping.month_num == month_num)
    if week:
        return query.filter(HistoricalMapping.week == week).order_by(HistoricalMapping.updated_at.desc(), HistoricalMapping.id.desc())
    return query.filter(HistoricalMapping.week.is_(None)).order_by(HistoricalMapping.updated_at.desc(), HistoricalMapping.id.desc())


def _history_category_scope(query, category_code: str | None):
    """历史记录按品类隔离：只接受本任务品类或无品类标注的记录。

    历史库早期导入未限制品类，出现过移动电源商品关联到 smartwatch 型号的情况；
    查找时排除明确属于其它品类的记录，避免跨品类误命中。
    """
    if not category_code:
        return query
    return query.filter(or_(
        HistoricalMapping.category_code == category_code,
        HistoricalMapping.category_code.is_(None),
    ))


def _history_lookup(db: Session, row: CleanedDataRecord, ctx: MatchContext | None = None) -> "HistoricalMapping | _HistoryHit | None":
    row_platform = (row.platform or "").lower()
    parsed = extract_item_id(row.item_url) if row.item_url else None
    keys = []
    if row_platform and row.item_id:
        keys.append(("item_id", row_platform, row.item_id))
    if parsed:
        parsed_platform, parsed_item_id = parsed
        keys.append(("item_id", parsed_platform, parsed_item_id))
    if row_platform and row.item_url:
        keys.append(("item_url", row_platform, row.item_url))
    item_name_norm = _normalize_history_name(row.item_name)
    if row_platform and item_name_norm:
        keys.append(("item_name", row_platform, item_name_norm))

    seen = set()
    deduped_keys = []
    for key in keys:
        if key not in seen:
            deduped_keys.append(key)
            seen.add(key)

    # ── 内存索引路径（run_match 已把任务所需历史库预载进 ctx）──────
    if ctx is not None and ctx.hist_item_id is not None:
        indexes = {
            "item_id": ctx.hist_item_id,
            "item_url": ctx.hist_item_url,
            "item_name": ctx.hist_item_name_norm,
        }
        return _history_lookup_in_memory(indexes, row, deduped_keys)

    for key_type, platform, value in deduped_keys:
        for year, month_num, week in _period_candidates(row):
            q = db.query(HistoricalMapping).filter(HistoricalMapping.platform == platform.lower())
            if key_type == "item_id":
                q = q.filter(HistoricalMapping.item_id == value)
            elif key_type == "item_url":
                q = q.filter(HistoricalMapping.item_url == value)
            else:
                q = q.filter(HistoricalMapping.item_name_norm == value)
            q = _history_category_scope(q, ctx.job_category_code if ctx else None)
            hit = _apply_history_period(q, year, month_num, week).first()
            if hit:
                return hit
    return None


class _HistoryHit:
    """内存索引命中的轻量结果：调用方只使用 model_id。"""

    __slots__ = ("model_id",)

    def __init__(self, model_id):
        self.model_id = model_id


def _history_lookup_in_memory(
    indexes: dict,
    row: CleanedDataRecord,
    deduped_keys: list,
) -> _HistoryHit | None:
    periods = _period_candidates(row)
    for key_type, platform, value in deduped_keys:
        # 与索引键一致的大小写归一化（平台已小写；键值 casefold 对齐 MySQL ci 排序规则）
        bucket = indexes[key_type].get((platform, value.casefold()))
        if not bucket:
            continue
        for p_year, p_month, p_week in periods:
            best: tuple | None = None
            for rec_year, rec_month, rec_week, updated_at, rid, model_id in bucket:
                if (rec_year, rec_month, rec_week) != (p_year, p_month, p_week):
                    continue
                sort_key = (updated_at if updated_at is not None else datetime.min, rid)
                if best is None or sort_key > best[0]:
                    best = (sort_key, model_id)
            if best is not None:
                return _HistoryHit(best[1])
    return None


def _history_platform_expr(db: Session):
    bind = db.get_bind()
    if bind is not None and bind.dialect.name == "sqlite":
        return func.lower(HistoricalMapping.platform)
    return HistoricalMapping.platform


def history_brand_references(db: Session, category_code: str | None, rows: list) -> dict[int, str]:
    """只清洗品牌按页查上月参考。历史无国家列，要求完整链接一致，不按标题猜品牌。"""
    if not category_code:
        return {}
    keys = {
        row.raw_data_id: [((row.platform or "").lower(), row.item_url, *period)
                          for period in _period_candidates(row)]
        for row in rows if row.platform and row.item_url
    }
    wanted = {key for group in keys.values() for key in group}
    if not wanted:
        return {}
    h = HistoricalMapping
    records = db.query(
        h.platform, h.item_url, h.year, h.month_num, h.week, h.brand_code_raw, h.brand_raw,
    ).filter(
        h.category_code == category_code,
        _history_platform_expr(db).in_({k[0] for k in wanted}),
        h.item_url.in_({k[1] for k in wanted}),
        h.month.in_({f"{k[2]:04d}-{k[3]:02d}" for k in wanted}),
    )
    brands = {}
    for record in records:
        key = (record.platform.lower(), record.item_url, record.year, record.month_num, record.week)
        brand = (record.brand_code_raw or record.brand_raw or "").strip()
        if key in wanted and not _is_generic_brand_code(brand):
            brands.setdefault(key, set()).add(brand)
    result = {}
    for raw_id, periods in keys.items():
        for key in periods:
            if key in brands:
                if len(brands[key]) == 1:
                    result[raw_id] = next(iter(brands[key]))
                break
    return result


def _build_history_index(db: Session, ctx: MatchContext, rows: list) -> None:
    """仅载入涉及平台的上个自然月，缺少月份时不猜测。"""
    platforms = {(r.platform or "").lower() for r in rows if r.platform}
    periods = {(y, m) for r in rows for y, m, _ in _period_candidates(r)}
    if not platforms or not periods:
        return

    query = (
        db.query(
            HistoricalMapping.platform,
            HistoricalMapping.item_id,
            HistoricalMapping.item_url,
            HistoricalMapping.item_name_norm,
            HistoricalMapping.year,
            HistoricalMapping.month_num,
            HistoricalMapping.week,
            HistoricalMapping.updated_at,
            HistoricalMapping.id,
            HistoricalMapping.model_id,
        )
        # 平台列是 utf8mb4_0900_ai_ci（大小写不敏感），MySQL 上直接 IN 与 func.lower 结果一致；
        # 包 func.lower 会让 MySQL 放弃 (platform, ...) 索引全表扫描 150 万行（实测 8s → 0.1s）。
        # SQLite（测试）比较区分大小写，仍用 func.lower 对齐。
        .filter(_history_platform_expr(db).in_(platforms))
    )
    query = query.filter(or_(*(and_(HistoricalMapping.year == y, HistoricalMapping.month_num == m)
                               for y, m in periods)))
    query = _history_category_scope(query, ctx.job_category_code)

    ctx.hist_item_id = {}
    ctx.hist_item_url = {}
    ctx.hist_item_name_norm = {}
    for row in query.all():
        # 键值大小写归一化，对齐 MySQL ci 排序规则下逐条查库的匹配行为
        platform = (row.platform or "").lower()
        record = (row.year, row.month_num, row.week, row.updated_at, row.id, row.model_id)
        if row.item_id:
            ctx.hist_item_id.setdefault((platform, row.item_id.casefold()), []).append(record)
        if row.item_url:
            ctx.hist_item_url.setdefault((platform, row.item_url.casefold()), []).append(record)
        if row.item_name_norm:
            ctx.hist_item_name_norm.setdefault((platform, row.item_name_norm.casefold()), []).append(record)


def _candidates_by_brand_raw(ctx: MatchContext, brand_raw: str) -> list[ModelRecord]:
    """按 brand_raw 缩窄品牌候选：依次尝试 brand_code 精确 / brand_name 精确 /
    brand_code 包含 / brand_name 包含。命中结果按 ctx.brand_raw_cache 缓存复用。"""
    if brand_raw in ctx.brand_raw_cache:
        return ctx.brand_raw_cache[brand_raw]
    bu = _norm(brand_raw)
    result: list[ModelRecord] = []
    seen: set[int] = set()

    def _add(lst: list[ModelRecord]):
        for m in lst:
            if m.id not in seen:
                result.append(m)
                seen.add(m.id)

    if bu in ctx.brand_code_index:
        _add(ctx.brand_code_index[bu])
    if bu in ctx.brand_name_index:
        _add(ctx.brand_name_index[bu])
    if not result:
        for bc, grp in ctx.brand_code_index.items():
            if bc and bc in bu:
                _add(grp)
    if not result:
        for bn, grp in ctx.brand_name_index.items():
            if len(bn) >= 2 and bn in bu:
                _add(grp)

    ctx.brand_raw_cache[brand_raw] = result
    return result


def _top_candidates(
    ctx: MatchContext,
    candidates: list[ModelRecord],
    item_upper: str,
    match_source: str,
    allow_alias: bool = True,
    n: int = 5,
) -> list[tuple]:
    """返回按 score 降序排列的前 n 个命中候选 (model, score, source)。"""
    scored = []
    for m in candidates:
        mc = _norm(m.model_code)
        mn = _norm(m.model_name) if m.model_name else None
        hit_len = 0

        if mc and mc in item_upper:
            hit_len = len(mc)
        elif mn and len(mn) >= 3 and mn in item_upper:
            hit_len = len(mn)
        elif allow_alias:
            for alias in ctx.alias_map.get(m.id, []):
                if alias and len(alias) >= 4 and alias in item_upper:
                    hit_len = len(alias)
                    break

        if hit_len > 0:
            scored.append((m, hit_len, match_source))

    scored.sort(key=lambda x: -x[1])
    return scored[:n]


def _grams(text: str) -> set[str]:
    """文本的一元/二元字符集合，用于按品牌/型号前缀剪枝候选。

    只含 1/2 字符前缀：若某键（品牌码/品牌名/型号码等）是文本的子串，
    其前 1 或 2 个字符必然出现在该位置的 grams 中，因此剪枝不丢失命中；
    后续仍保留逐键的 `in` 精确判定，语义与剪枝前完全一致。
    """
    if not text:
        return set()
    grams = set()
    for i in range(len(text)):
        grams.add(text[i])
        if i + 1 < len(text):
            grams.add(text[i : i + 2])
    return grams


def _key_prefixes(key: str) -> list[str]:
    return [p for p in {key[:1], key[:2]} if p]


def _index_keys_by_grams(prefix_index: dict, order: dict, grams: set) -> list:
    """返回前缀出现在 grams 中的索引键，按索引插入顺序排序。

    顺序保持与直接遍历索引一致，确保并列同分时的选取结果不变。
    """
    keys = []
    seen = set()
    for g in grams:
        for key in prefix_index.get(g, ()):
            if key not in seen:
                seen.add(key)
                keys.append(key)
    keys.sort(key=order.__getitem__)
    return keys


_WHITE_LABEL_ALLOWED_BRAND_VALUES = {"无品牌", "无牌", "白牌", "公模"}


def _brand_text_blocks_white_label(value: str | None) -> bool:
    """有明确品牌文字但品牌库没认出来时，不能直接归「无品牌」。

    例如原品牌「硕科思」「罗巴赫（LUOBAHE）」仍应留在待确认/未识别品牌，
    避免把漏采品牌误判成白牌。只有空、占位符或明确「无品牌」文案才放行。
    """
    text = _norm(value)
    if not text or set(text) == {"-"}:
        return False
    return text not in _WHITE_LABEL_ALLOWED_BRAND_VALUES


def _match_white_label(item_upper: str, ctx: MatchContext):
    """S5 白牌/公模归类：按品类关键词规则选择占位型号。

    仅在品类策略启用、且前面的品牌/型号匹配都失败时调用。
    返回 (占位型号, 命中规则)；未命中时返回兜底型号。
    """
    policy = ctx.white_label_policy
    if not policy or not policy.enabled:
        return None, None
    for rule in ctx.white_label_rules:
        model = ctx.white_label_models.get(rule.model_id)
        if model is None:
            continue
        keyword = _norm(rule.keyword)
        if not keyword:
            continue
        hit = item_upper == keyword if rule.match_type == "exact" else keyword in item_upper
        if hit:
            return model, rule
    if policy.unmatched_model_id:
        return ctx.white_label_models.get(policy.unmatched_model_id), None
    return None, None


def _match_text_stages(
    raw,
    item_upper: str,
    url_brand_hint: str | None,
    ctx: MatchContext,
    stage_time: dict | None = None,
) -> tuple[ModelRecord | None, str | None, bool, list[tuple]]:
    """S1-S4 文本匹配主体。返回 (best_model, match_source, brand_identified, row_candidates)。

    - S1: url_brand_hint 或 raw.brand_raw 缩窄品牌 → 品牌内取型号。
    - S2: 商品名里找 brand_code。
    - S3: 商品名里找 brand_name。
    - S4: 品牌完全未识别时的全局长码兜底。

    ``stage_time`` 非空时累计各阶段耗时（诊断用）。
    """
    best_model: ModelRecord | None = None
    brand_identified = False
    match_source: str | None = None
    row_candidates: list[tuple] = []

    def _acc(stage: str, t0: float) -> None:
        if stage_time is not None:
            stage_time[stage] = stage_time.get(stage, 0.0) + (time.perf_counter() - t0)

    if url_brand_hint:
        # URL 映射中有品牌线索：只在该品牌下查型号，跳过 S2/S3/S4
        _t0 = time.perf_counter()
        candidates = _candidates_by_brand_raw(ctx, url_brand_hint)
        if candidates:
            brand_identified = True
            top = _top_candidates(ctx, candidates, item_upper, "s1")
            row_candidates.extend(top)
            if top:
                best_model = top[0][0]
                match_source = "s1"
        _acc("s1", _t0)
    else:
        # S1: 用 brand_raw 缩窄候选
        if raw.brand_raw:
            _t0 = time.perf_counter()
            candidates = _candidates_by_brand_raw(ctx, raw.brand_raw)
            if candidates:
                brand_identified = True
                top = _top_candidates(ctx, candidates, item_upper, "s1")
                row_candidates.extend(top)
                if top:
                    best_model = top[0][0]
                    match_source = "s1"
            _acc("s1", _t0)

        # S2: item_name 里找 brand_code（前缀索引剪枝）
        if best_model is None:
            _t0 = time.perf_counter()
            grams = _grams(item_upper)
            for bc in _index_keys_by_grams(ctx.brand_code_prefix, ctx.brand_code_order, grams):
                if bc in item_upper:
                    brand_identified = True
                    top = _top_candidates(ctx, ctx.brand_code_index[bc], item_upper, "s2")
                    row_candidates.extend(top)
                    if top:
                        if len(_norm(top[0][0].model_code)) > len(_norm(best_model.model_code) if best_model else ""):
                            best_model = top[0][0]
                            match_source = "s2"
            _acc("s2", _t0)

        # S3: item_name 里找 brand_name
        if best_model is None:
            _t0 = time.perf_counter()
            for bn in _index_keys_by_grams(ctx.brand_name_prefix, ctx.brand_name_order, grams):
                if len(bn) >= 2 and bn in item_upper:
                    brand_identified = True
                    top = _top_candidates(ctx, ctx.brand_name_index[bn], item_upper, "s3")
                    row_candidates.extend(top)
                    if top:
                        if len(_norm(top[0][0].model_code)) > len(_norm(best_model.model_code) if best_model else ""):
                            best_model = top[0][0]
                            match_source = "s3"
            _acc("s3", _t0)

        # S4: 仅在品牌完全未识别时才做全局长码兜底（前缀剪枝）
        if best_model is None and not brand_identified:
            _t0 = time.perf_counter()
            pruned = []
            seen = set()
            for g in grams:
                for m in ctx.model_prefix.get(g, ()):
                    if m.id not in seen:
                        seen.add(m.id)
                        pruned.append(m)
            pruned.sort(key=lambda m: ctx.long_code_model_order[m.id])
            top = _top_candidates(ctx, pruned, item_upper, "s4", allow_alias=False)
            row_candidates.extend(top)
            if top:
                best_model = top[0][0]
                match_source = "s4"
            _acc("s4", _t0)

    return best_model, match_source, brand_identified, row_candidates


def run_match(db: Session, clean_job_id: int, progress_cb=None, commit: bool = True,
              stage_progress_cb=None, strict_audit: bool = False,
              raw_data_ids: list[int] | Select | None = None) -> dict:
    """
    progress_cb(processed: int, total: int, matched: int) — 每批次调用一次
    """
    _t0 = time.perf_counter()
    result_scope = [MatchResult.clean_job_id == clean_job_id]
    cleaned_scope = [CleanedDataRecord.clean_job_id == clean_job_id]
    if raw_data_ids is not None:
        result_scope.append(MatchResult.raw_data_id.in_(raw_data_ids))
        cleaned_scope.append(CleanedDataRecord.raw_data_id.in_(raw_data_ids))
    # Re-matching must not replace this task's explicit changes with last month's data.
    saved = db.query(MatchResult.raw_data_id, MatchResult.id, MatchResult.match_status).filter(
        *result_scope, or_(
            and_(MatchResult.match_source == "task_edit", MatchResult.match_status.in_(("confirmed", "disputed"))),
            and_(MatchResult.match_source == "monitor_assist", MatchResult.match_status.in_(("confirmed", "model_pending", "attrs_pending"))),
            and_(MatchResult.match_status == "disputed", MatchResult.matched_by == "manual",
                 MatchResult.review_note.like("显示器辅助复核 · %")),
            and_(MatchResult.prev_task_specs.isnot(None), MatchResult.match_status.in_(("ignored", "excluded"))),
        )).all()
    saved_confirmed = sum(row.match_status == "confirmed" for row in saved)
    saved_ignored = sum(row.match_status == "ignored" for row in saved)
    if saved:
        result_scope.append(~MatchResult.id.in_([r.id for r in saved]))
        cleaned_scope.append(~CleanedDataRecord.raw_data_id.in_([r.raw_data_id for r in saved]))
    # ── 删除旧结果（支持重跑）────────────────────────────────────
    # ``ignored`` is a task-local manual decision.  Matching is deliberately
    # rebuildable, so retain the decision by raw_data_id before deleting the
    # old rows and restore it below.  It is not loaded from item_exclusions:
    # that table represents the separate cross-task ``excluded`` behaviour.
    ignored_snapshot = {
        raw_data_id: (
            review_note, reviewed_at,
            prev_match_status, prev_model_id, prev_matched_by,
            prev_match_source, prev_dispute_reason, prev_review_note, prev_reviewed_at,
        )
        for (
            raw_data_id, review_note, reviewed_at,
            prev_match_status, prev_model_id, prev_matched_by,
            prev_match_source, prev_dispute_reason, prev_review_note, prev_reviewed_at,
        ) in db.query(
            MatchResult.raw_data_id,
            MatchResult.review_note,
            MatchResult.reviewed_at,
            MatchResult.prev_match_status,
            MatchResult.prev_model_id,
            MatchResult.prev_matched_by,
            MatchResult.prev_match_source,
            MatchResult.prev_dispute_reason,
            MatchResult.prev_review_note,
            MatchResult.prev_reviewed_at,
        )
        .filter(
            *result_scope,
            MatchResult.match_status == "ignored",
        )
        .all()
    }

    old_mr_ids = [
        r.id for r in db.query(MatchResult.id)
        .filter(*result_scope)
        .all()
    ]
    # 重跑匹配会删除旧 match_results，人工填写的扩展字段值按 raw_data_id 暂存后恢复，
    # 避免分析师重新清洗后又要重填「智能」等人工标记。
    extra_value_snapshot: dict[int, dict[str, str]] = {}
    if old_mr_ids:
        old_raw_by_mr = {
            mr_id: raw_id
            for mr_id, raw_id in db.query(MatchResult.id, MatchResult.raw_data_id)
            .filter(MatchResult.id.in_(old_mr_ids))
            .all()
        }
        for row in (
            db.query(MatchResultExtraValue)
            .filter(
                MatchResultExtraValue.match_result_id.in_(old_mr_ids),
                MatchResultExtraValue.source == "manual",
            )
            .all()
        ):
            raw_id = old_raw_by_mr.get(row.match_result_id)
            if raw_id is None or row.field_value is None:
                continue
            extra_value_snapshot.setdefault(raw_id, {})[row.field_key] = row.field_value

    if old_mr_ids:
        db.query(MatchResultAttr).filter(
            MatchResultAttr.match_result_id.in_(old_mr_ids)
        ).delete(synchronize_session=False)
        db.query(MatchResultCandidate).filter(
            MatchResultCandidate.match_result_id.in_(old_mr_ids)
        ).delete(synchronize_session=False)
        db.query(MatchResultExtraValue).filter(
            MatchResultExtraValue.match_result_id.in_(old_mr_ids)
        ).delete(synchronize_session=False)
    db.query(MatchResult).filter(*result_scope).delete(
        synchronize_session=False
    )
    _t1 = time.perf_counter()

    clean_job = db.query(CleanJobRecord).filter(CleanJobRecord.id == clean_job_id).first()
    job_category_code = None
    if clean_job:
        job_category_code = clean_job.category_code or clean_job.dispatch_category_code

    # ── 加载清洗数据 ──────────────────────────────────────────────
    cleaned_rows = (
        db.query(CleanedDataRecord)
        .filter(*cleaned_scope)
        .all()
    )
    # 与 S0 使用同一次 URL 解析结果；不能用原始 platform/item_id 替代链接键。
    url_infos = [extract_item_id(row.item_url) if row.item_url else None for row in cleaned_rows]
    if stage_progress_cb:
        stage_progress_cb("型号匹配中", 0, len(cleaned_rows))
    if raw_data_ids is not None and not cleaned_rows and not saved:
        if progress_cb:
            progress_cb(0, 0, 0)
        return {"total": 0, "matched": 0, "ignored": 0, "pending": 0}
    _t2 = time.perf_counter()
    ctx = _load_match_context(db, job_category_code)
    keys_by_month: dict[int | None, set] = {}
    for row, key in zip(cleaned_rows, url_infos):
        if key is not None and row.raw_data_id not in ignored_snapshot:
            keys_by_month.setdefault(row.month, set()).add(key)
    maps_by_month = {month: _build_url_maps(db, ctx.url_reusable_model_ids, keys, month)
                     for month, keys in keys_by_month.items()}
    valid_model_ids = ctx.valid_model_ids
    explicit_rules = ctx.explicit_rules
    if commit:
        # 每批 commit 会 expire 会话内全部对象（expire_on_commit），之后访问型号/
        # 清洗行/规则的属性会逐个触发单行 SELECT（headphone 3 万行任务因此跑了 20 分钟+）。
        # 这些对象在匹配中只读，移出会话后保留已加载的值，commit 不再使其失效。
        white_label_objects = (*ctx.white_label_rules, *ctx.white_label_models.values())
        if ctx.white_label_policy is not None:
            white_label_objects += (ctx.white_label_policy,)
        for obj in (*ctx.models, *explicit_rules, *cleaned_rows, *white_label_objects):
            if obj in db:
                db.expunge(obj)
    _t3 = time.perf_counter()
    # 历史库一次性载入内存索引，避免逐行 N+1 查询（headphone 2.3 万行曾耗时约 5 分钟）
    _build_history_index(db, ctx, cleaned_rows)
    previous_edits = _previous_edits(db, ctx, cleaned_rows)
    _t3b = time.perf_counter()

    results: list[MatchResult] = []
    matched_count = 0
    ignored_count = 0
    BATCH = 500
    total = len(cleaned_rows)
    # raw_data_id → list of (model, score, source) for S1-S4 hits
    raw_data_candidates: dict[int, list[tuple]] = {}
    stage_time: dict[str, float] = {}

    def _acc(stage: str, t0: float) -> None:
        stage_time[stage] = stage_time.get(stage, 0.0) + (time.perf_counter() - t0)

    for i, (row, url_info) in enumerate(zip(cleaned_rows, url_infos)):
        # A task-local ignored row must not enter any matching stage, even on
        # a rerun.  Restore only the minimal manual metadata needed by the
        # ignored tab; no model, attributes, URL mapping, or exclusion-store
        # entry is carried over.
        if row.raw_data_id in ignored_snapshot:
            (
                review_note, reviewed_at,
                prev_match_status, prev_model_id, prev_matched_by,
                prev_match_source, prev_dispute_reason, prev_review_note, prev_reviewed_at,
            ) = ignored_snapshot[row.raw_data_id]
            results.append(MatchResult(
                clean_job_id=clean_job_id,
                raw_data_id=row.raw_data_id,
                model_id=None,
                match_status="ignored",
                matched_by="manual",
                match_source="manual",
                review_note=review_note,
                reviewed_at=reviewed_at,
                prev_match_status=prev_match_status,
                prev_model_id=prev_model_id,
                prev_matched_by=prev_matched_by,
                prev_match_source=prev_match_source,
                prev_dispute_reason=prev_dispute_reason,
                prev_review_note=prev_review_note,
                prev_reviewed_at=prev_reviewed_at,
            ))
            ignored_count += 1
            if len(results) >= BATCH:
                db.bulk_save_objects(results)
                if commit:
                    db.commit()
                else:
                    db.flush()
                if progress_cb:
                    progress_cb(i + 1, total, matched_count)
                results = []
            continue

        _t_stage = time.perf_counter()
        item_upper = _norm(row.item_name)

        # ── S0: URL精确匹配 ────────────────────────────────────
        url_brand_hint: str | None = None
        prior_edit = previous_edits.get(_edit_key(row, _prior(row)))
        if url_info or prior_edit:
            url_map, url_brand_map = maps_by_month.get(row.month, ({}, {}))
            url_model_id = prior_edit[0] if prior_edit else url_map.get(url_info)
            if url_model_id:
                results.append(MatchResult(
                    clean_job_id=clean_job_id,
                    raw_data_id=row.raw_data_id,
                    model_id=url_model_id,
                    match_status="matched" if prior_edit else "url_matched",
                    matched_by="auto",
                    task_specs=prior_edit[1] if prior_edit else None,
                    match_source="previous_edit" if prior_edit else "s0",
                ))
                matched_count += int(_guard_reuse(ctx, row, results[-1]))
                if len(results) >= BATCH:
                    db.bulk_save_objects(results)
                    if commit:
                        db.commit()
                    else:
                        db.flush()
                    if progress_cb:
                        progress_cb(i + 1, total, matched_count)
                    results = []
                _acc("s0", _t_stage)
                continue  # 跳过 S1-S4
            # model_id=NULL 但 brand_code 有值：作为 S1 品牌线索
            url_brand_hint = url_brand_map.get(url_info)
        _acc("s0", _t_stage)

        # ── S0.1: 人工排除沉淀库沿用 ───────────────────────────────
        _t_stage = time.perf_counter()
        if _is_excluded(ctx, *(url_info or (None, None)), row.item_name):
            results.append(MatchResult(
                clean_job_id=clean_job_id,
                raw_data_id=row.raw_data_id,
                model_id=None,
                match_status="excluded",
                matched_by="auto",
                match_source="exclude_reuse",
            ))
            if len(results) >= BATCH:
                db.bulk_save_objects(results)
                if commit:
                    db.commit()
                else:
                    db.flush()
                if progress_cb:
                    progress_cb(i + 1, total, matched_count)
                results = []
            _acc("s01", _t_stage)
            continue
        _acc("s01", _t_stage)

        # ── S0.2: 历史库精确匹配 ─────────────────────────────────
        _t_stage = time.perf_counter()
        hist_hit = _history_lookup(db, row, ctx)
        if hist_hit:
            historical_model_id = (
                hist_hit.model_id
                if hist_hit.model_id in ctx.history_reusable_model_ids
                else None
            )
            if historical_model_id:
                results.append(MatchResult(
                    clean_job_id=clean_job_id,
                    raw_data_id=row.raw_data_id,
                    model_id=historical_model_id,
                    match_status="matched",
                    matched_by="auto",
                    match_source="historical",
                    brand_identified=1,
                ))
                matched_count += int(_guard_reuse(ctx, row, results[-1]))
                if len(results) >= BATCH:
                    db.bulk_save_objects(results)
                    if commit:
                        db.commit()
                    else:
                        db.flush()
                    if progress_cb:
                        progress_cb(i + 1, total, matched_count)
                    results = []
                _acc("hist", _t_stage)
                continue  # 历史命中且型号可用，跳过 S0.5 / S1-S4
            # 历史命中但没有可用型号时不能直接判待处理，继续走后续匹配。
        _acc("hist", _t_stage)

        # ── S0.5: 显式规则匹配 ─────────────────────────────────────
        _t_stage = time.perf_counter()
        s05_model_id: int | None = None
        for rule in explicit_rules:
            kw = rule.keyword.upper()
            if rule.match_type == "exact":
                if item_upper == kw:
                    s05_model_id = rule.model_id
                    break
            else:  # contains
                if kw in item_upper:
                    s05_model_id = rule.model_id
                    break

        if s05_model_id is not None:
            status = "matched"
            results.append(MatchResult(
                clean_job_id=clean_job_id,
                raw_data_id=row.raw_data_id,
                model_id=s05_model_id,
                match_status=status,
                matched_by="auto",
                match_source="s0.5",
                brand_identified=1,
            ))
            matched_count += 1
            if len(results) >= BATCH:
                db.bulk_save_objects(results)
                if commit:
                    db.commit()
                else:
                    db.flush()
                if progress_cb:
                    progress_cb(i + 1, total, matched_count)
                results = []
            _acc("s05", _t_stage)
            continue  # 跳过 S1-S4
        _acc("s05", _t_stage)

        # ── S1-S4 文本匹配 ─────────────────────────────────────
        _t_stage = time.perf_counter()
        best_model, match_source, brand_identified, row_candidates = _match_text_stages(
            row, item_upper, url_brand_hint, ctx, stage_time=stage_time,
        )
        _acc("s14", _t_stage)

        # 记录候选（仅当有多于1个候选或best_model有候选时）
        if row_candidates:
            raw_data_candidates[row.raw_data_id] = row_candidates

        if best_model:
            # url_info 不为 None → URL存在但不在映射表 → 需人工审核
            status = "text_only" if url_info else "matched"
            results.append(MatchResult(
                clean_job_id=clean_job_id,
                raw_data_id=row.raw_data_id,
                model_id=best_model.id,
                match_status=status,
                matched_by="auto",
                match_source=match_source,
                brand_identified=1 if brand_identified else 0,
            ))
            matched_count += 1
        else:
            white_label_model = None
            policy = ctx.white_label_policy
            if (
                policy is not None
                and policy.enabled
                and policy.mode in ("auto", "suggest")
                and not brand_identified
                and not _brand_text_blocks_white_label(row.brand_raw)
            ):
                white_label_model, _ = _match_white_label(item_upper, ctx)

            if white_label_model is not None and policy.mode == "auto":
                results.append(MatchResult(
                    clean_job_id=clean_job_id,
                    raw_data_id=row.raw_data_id,
                    model_id=white_label_model.id,
                    match_status="matched",
                    matched_by="auto",
                    match_source="white_label",
                    brand_identified=1,
                ))
                matched_count += 1
            elif white_label_model is not None and policy.mode == "suggest":
                # 半自动：只给候选，不直接发布；品牌标记为已识别，进入「待确认」
                raw_data_candidates.setdefault(row.raw_data_id, []).append(
                    (white_label_model, 100, "white_label")
                )
                results.append(MatchResult(
                    clean_job_id=clean_job_id,
                    raw_data_id=row.raw_data_id,
                    model_id=None,
                    match_status="pending",
                    matched_by="auto",
                    match_source=None,
                    brand_identified=1,
                ))
            else:
                results.append(MatchResult(
                    clean_job_id=clean_job_id,
                    raw_data_id=row.raw_data_id,
                    model_id=None,
                    match_status="pending",
                    matched_by="auto",
                    match_source=None,
                    brand_identified=1 if brand_identified else 0,
                ))

        if len(results) >= BATCH:
            db.bulk_save_objects(results)
            if commit:
                db.commit()
            else:
                db.flush()
            if progress_cb:
                progress_cb(i + 1, total, matched_count)
            results = []

    if results:
        db.bulk_save_objects(results)
        if commit:
            db.commit()
        else:
            db.flush()
    if progress_cb:
        progress_cb(total, total, matched_count)
    _t4 = time.perf_counter()

    # ── 写入候选记录 ──────────────────────────────────────────────
    if raw_data_candidates:
        # 查询所有新写入的 match_results，以 raw_data_id 为键
        mr_by_raw: dict[int, int] = {
            r.raw_data_id: r.id
            for r in db.query(MatchResult.raw_data_id, MatchResult.id)
            .filter(*result_scope)
            .all()
        }
        candidate_records = []
        for raw_data_id, cands in raw_data_candidates.items():
            mr_id = mr_by_raw.get(raw_data_id)
            if mr_id is None:
                continue
            # 去重：同一 model_id 保留最高分
            seen: dict[int, tuple] = {}
            for model, score, source in cands:
                if model.id not in seen or score > seen[model.id][1]:
                    seen[model.id] = (model, score, source)
            sorted_cands = sorted(seen.values(), key=lambda x: -x[1])[:5]
            for rank, (model, score, source) in enumerate(sorted_cands, start=1):
                candidate_records.append(MatchResultCandidate(
                    match_result_id=mr_id,
                    model_id=model.id,
                    match_source=source,
                    score=score,
                    rank=rank,
                ))
        if candidate_records:
            db.bulk_save_objects(candidate_records)
            if commit:
                db.commit()
            else:
                db.flush()

    # ── 恢复重跑前暂存的人工扩展字段值 ─────────────────────────────
    if extra_value_snapshot:
        if commit:
            db.commit()
        else:
            db.flush()
        new_mr_by_raw = {
            raw_id: mr_id
            for raw_id, mr_id in db.query(MatchResult.raw_data_id, MatchResult.id)
            .filter(*result_scope)
            .all()
        }
        restored = []
        for raw_id, values in extra_value_snapshot.items():
            mr_id = new_mr_by_raw.get(raw_id)
            if mr_id is None:
                continue
            for field_key, field_value in values.items():
                restored.append(MatchResultExtraValue(
                    match_result_id=mr_id,
                    field_key=field_key,
                    field_value=field_value,
                    source="manual",
                ))
        if restored:
            db.bulk_save_objects(restored)
            if commit:
                db.commit()
            else:
                db.flush()

    # 触发属性匹配（仅对 matched/url_matched 状态）
    matched_result_ids = [
        r.id for r in db.query(MatchResult)
        .filter(
            *result_scope,
            MatchResult.match_status.in_(["matched", "url_matched"]),
        )
        .all()
    ]
    if matched_result_ids:
        if stage_progress_cb:
            stage_progress_cb("属性匹配中", 0, len(matched_result_ids))
        run_attribute_matching(db, matched_result_ids, commit=commit, **({
            "progress_cb": lambda done, total: stage_progress_cb("属性匹配中", done, total),
        } if stage_progress_cb else {}))
        if stage_progress_cb:
            stage_progress_cb("价格审核中", 0, len(matched_result_ids))
        audit_kwargs = {"progress_cb": lambda done, total: stage_progress_cb("价格审核中", done, total)} if stage_progress_cb else {}
        if commit and not strict_audit:
            try:
                audit_price(db, matched_result_ids, commit=commit, **audit_kwargs)
            except Exception:
                logger.exception("Price audit failed after matching clean_job_id=%s", clean_job_id)
                db.rollback()
        else:
            audit_price(db, matched_result_ids, commit=commit, **audit_kwargs)

    logger.info(
        "run_match job=%s total=%d matched=%d ignored=%d old=%.1fs ctx=%.1fs load=%.1fs hist=%.1fs loop=%.1fs cand=%.1fs total=%.1fs s0=%.1fs s01=%.1fs s0_2=%.1fs s05=%.1fs s14=%.1fs(s1=%.1fs s2=%.1fs s3=%.1fs s4=%.1fs)",
        clean_job_id, total, matched_count, ignored_count,
        _t1 - _t0, _t3 - _t2, _t2 - _t1, _t3b - _t3, _t4 - _t3b, time.perf_counter() - _t4, time.perf_counter() - _t0,
        stage_time.get("s0", 0.0), stage_time.get("s01", 0.0), stage_time.get("hist", 0.0),
        stage_time.get("s05", 0.0), stage_time.get("s14", 0.0),
        stage_time.get("s1", 0.0), stage_time.get("s2", 0.0), stage_time.get("s3", 0.0), stage_time.get("s4", 0.0),
    )
    return {
        "total": total + len(saved),
        "matched": matched_count + saved_confirmed,
        "ignored": ignored_count + saved_ignored,
        "pending": total + len(saved) - matched_count - saved_confirmed - ignored_count - saved_ignored,
    }


def run_match_for_result(
    db: Session,
    match_result_id: int,
    commit: bool = True,
) -> MatchResult:
    """按 match_result 当前 clean_job 品类跑一次单条匹配，就地更新 match_status/model_id/
    match_source/matched_by/brand_identified 及关联候选。适用于「转移到其他任务后重跑」等场景。

    调用方需保证：
      - match_result 状态已重置为 pending；
      - 旧的 MatchResultCandidate / MatchResultAttr 已清空（本函数不再删除）。
    """
    mr = db.query(MatchResult).filter(MatchResult.id == match_result_id).first()
    if not mr:
        raise ValueError(f"match_result {match_result_id} 不存在")

    raw = db.query(RawDataRecord).filter(RawDataRecord.id == mr.raw_data_id).first()
    if not raw:
        # 找不到原始记录，保持 pending
        mr.match_status = "pending"
        mr.model_id = None
        mr.match_source = None
        if commit:
            db.commit()
        return mr

    clean_job = db.query(CleanJobRecord).filter(CleanJobRecord.id == mr.clean_job_id).first()
    job_category_code = None
    if clean_job:
        job_category_code = clean_job.category_code or clean_job.dispatch_category_code

    url_info = extract_item_id(raw.item_url) if raw.item_url else None
    ctx = _load_match_context(db, job_category_code, [url_info] if url_info else (), raw.month)

    mr.task_specs = None
    prior_edit = _previous_edits(db, ctx, [raw]).get(_edit_key(raw, _prior(raw)))
    if prior_edit:
        mr.model_id, mr.task_specs = prior_edit
        mr.match_status, mr.match_source = "matched", "previous_edit"
        mr.matched_by, mr.brand_identified = "auto", 1
        _guard_reuse(ctx, raw, mr)
        if commit:
            db.commit()
        return mr
    item_upper = _norm(raw.item_name)

    # ── S0: URL 精确匹配 ─────────────────────────────────────
    url_brand_hint: str | None = None
    if url_info:
        platform, item_id = url_info
        url_model_id = ctx.url_map.get((platform, item_id))
        if url_model_id:
            mr.model_id = url_model_id
            mr.match_status = "url_matched"
            mr.matched_by = "auto"
            mr.match_source = "s0"
            mr.brand_identified = 1
            _guard_reuse(ctx, raw, mr)
            if commit:
                db.commit()
            return mr
        url_brand_hint = ctx.url_brand_map.get((platform, item_id))

    # ── S0.1: 人工排除沉淀库沿用 ───────────────────────────────
    if _is_excluded(ctx, *(url_info or (None, None)), raw.item_name):
        mr.model_id = None
        mr.match_status = "excluded"
        mr.matched_by = "auto"
        mr.match_source = "exclude_reuse"
        mr.brand_identified = 0
        if commit:
            db.commit()
        return mr

    # ── S0.2: 历史库精确匹配 ─────────────────────────────────
    hist_hit = _history_lookup(db, raw, ctx)
    if hist_hit:
        historical_model_id = (
            hist_hit.model_id
            if hist_hit.model_id in ctx.history_reusable_model_ids
            else None
        )
        if historical_model_id:
            mr.model_id = historical_model_id
            mr.match_status = "matched"
            mr.matched_by = "auto"
            mr.match_source = "historical"
            mr.brand_identified = 1
            _guard_reuse(ctx, raw, mr)
            if commit:
                db.commit()
            return mr
        # 历史命中但无可用型号：继续走 S0.5 / S1-S4，而不是直接 pending。

    # ── S0.5: 显式规则匹配 ───────────────────────────────────
    s05_model_id: int | None = None
    for rule in ctx.explicit_rules:
        kw = rule.keyword.upper()
        if rule.match_type == "exact":
            if item_upper == kw:
                s05_model_id = rule.model_id
                break
        else:
            if kw in item_upper:
                s05_model_id = rule.model_id
                break

    if s05_model_id is not None:
        mr.model_id = s05_model_id
        mr.match_status = "matched"
        mr.matched_by = "auto"
        mr.match_source = "s0.5"
        mr.brand_identified = 1
        if commit:
            db.commit()
        return mr

    # ── S1-S4 文本匹配 ───────────────────────────────────────
    best_model, match_source, brand_identified, row_candidates = _match_text_stages(
        raw, item_upper, url_brand_hint, ctx,
    )

    if row_candidates:
        seen: dict[int, tuple] = {}
        for model, score, source in row_candidates:
            if model.id not in seen or score > seen[model.id][1]:
                seen[model.id] = (model, score, source)
        sorted_cands = sorted(seen.values(), key=lambda x: -x[1])[:5]
        for rank, (model, score, source) in enumerate(sorted_cands, start=1):
            db.add(MatchResultCandidate(
                match_result_id=mr.id,
                model_id=model.id,
                match_source=source,
                score=score,
                rank=rank,
            ))

    if best_model:
        # url_info 不为 None → URL存在但不在映射表，需人工审核
        mr.match_status = "text_only" if url_info else "matched"
        mr.model_id = best_model.id
        mr.match_source = match_source
        mr.brand_identified = 1 if brand_identified else 0
    else:
        white_label_model = None
        policy = ctx.white_label_policy
        if (
            policy is not None
            and policy.enabled
            and policy.mode in ("auto", "suggest")
            and not brand_identified
            and not _brand_text_blocks_white_label(raw.brand_raw)
        ):
            white_label_model, _ = _match_white_label(item_upper, ctx)

        if white_label_model is not None and policy.mode == "auto":
            mr.match_status = "matched"
            mr.model_id = white_label_model.id
            mr.match_source = "white_label"
            mr.brand_identified = 1
        elif white_label_model is not None and policy.mode == "suggest":
            db.add(MatchResultCandidate(
                match_result_id=mr.id,
                model_id=white_label_model.id,
                match_source="white_label",
                score=100,
                rank=1,
            ))
            mr.match_status = "pending"
            mr.model_id = None
            mr.match_source = None
            mr.brand_identified = 1
        else:
            mr.match_status = "pending"
            mr.model_id = None
            mr.match_source = None
            mr.brand_identified = 1 if brand_identified else 0

    mr.matched_by = "auto"

    if commit:
        db.commit()
    return mr

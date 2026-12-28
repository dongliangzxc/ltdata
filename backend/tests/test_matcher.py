"""
matcher.py 单元测试
使用内存 SQLite，不依赖 MySQL。

包含：
  - 核心回归测试（S1-S4 匹配逻辑）
  - S0.5 显式规则和 brand_identified 字段测试（TDD）
"""
from app.models.schemas import (
    UploadFileRecord, RawDataRecord, CleanJobRecord, CleanedDataRecord,
    ModelRecord, ModelAlias, MatchResult, MatchRule, ItemUrlMapping,
    MatchResultCandidate,
)
from app.services.matcher import run_match


def _seed(db, *, brand_code, model_code, brand_name=None, model_name=None, category_name="TEST"):
    """向 db 插入一条 ModelRecord，返回该记录。"""
    m = ModelRecord(
        brand_code=brand_code,
        model_code=model_code,
        brand_name=brand_name or brand_code,
        model_name=model_name or model_code,
        category_code=category_name,
    )
    db.add(m)
    db.flush()
    return m


def _seed_clean_row(db, *, brand_raw, item_name):
    """插入 UploadFileRecord + RawDataRecord + CleanJobRecord + CleanedDataRecord，返回 clean_job_id。"""
    # 创建 FK 父级记录
    upload = UploadFileRecord(filename="test.xlsx", status="done", row_count=1)
    db.add(upload)
    db.flush()
    raw = RawDataRecord(file_id=upload.id, item_name=item_name, brand_raw=brand_raw)
    db.add(raw)
    db.flush()

    job = CleanJobRecord(file_ids=[upload.id], rules={}, status="done", row_in=1, row_out=1)
    db.add(job)
    db.flush()
    row = CleanedDataRecord(
        raw_data_id=raw.id,
        clean_job_id=job.id,
        brand_raw=brand_raw,
        item_name=item_name,
    )
    db.add(row)
    db.flush()
    return job.id


def _seed_clean_row_with_url(db, *, brand_raw, item_name, item_id, item_url,
                             platform="jd", month=202609, category_code="video_doorbell"):
    """插入带 URL/品类 的清洗数据，用于 URL 映射（S0）相关测试。返回 clean_job_id。"""
    upload = UploadFileRecord(filename="url.xlsx", platform=platform, month_range="202609", row_count=1)
    db.add(upload)
    db.flush()
    raw = RawDataRecord(
        file_id=upload.id, platform=platform, month=month,
        item_name=item_name, brand_raw=brand_raw,
        item_id=item_id, item_url=item_url,
    )
    db.add(raw)
    db.flush()

    job = CleanJobRecord(file_ids=[upload.id], rules={}, status="done", row_in=1, row_out=1,
                         category_code=category_code, platform=platform)
    db.add(job)
    db.flush()
    row = CleanedDataRecord(
        raw_data_id=raw.id, clean_job_id=job.id,
        platform=platform, month=month,
        item_name=item_name, brand_raw=brand_raw,
        item_id=item_id, item_url=item_url,
    )
    db.add(row)
    db.flush()
    return job.id


def _setup_base(db):
    """创建最小可用的 model + cleaned_data"""
    model = ModelRecord(brand_code="SONY", model_code="HT-A7000", brand_name="Sony")
    db.add(model)
    f = UploadFileRecord(filename="t.xlsx", platform="jd", month_range="202507", row_count=1)
    db.add(f)
    db.flush()

    raw = RawDataRecord(
        file_id=f.id, platform="jd", month=202507,
        item_name="索尼 HT-A7000 回音壁", brand_raw="索尼",
        item_id="001", sales_qty=5, price=3999,
    )
    db.add(raw)
    db.flush()

    job = CleanJobRecord(file_ids=[f.id], rules={}, status="done", row_in=1, row_out=1)
    db.add(job)
    db.flush()

    cleaned = CleanedDataRecord(
        raw_data_id=raw.id, clean_job_id=job.id,
        platform="jd", month=202507,
        item_name="索尼 HT-A7000 回音壁", brand_raw="索尼",
        item_id="001", sales_qty=5, price=3999, brand_std="SONY",
    )
    db.add(cleaned)
    db.commit()
    return model, job


# ── 核心回归测试 ────────────────────────────────────────────────

def test_brand_matched_but_no_model_should_be_pending(db):
    """品牌识别到但所有型号都不在商品名中 → pending，不应跨品牌误匹配。"""
    # EDIFIER 品牌，型号 B1/B2/G7000，均不在商品名里
    _seed(db, brand_code="EDIFIER", model_code="B1")
    _seed(db, brand_code="EDIFIER", model_code="B2")
    _seed(db, brand_code="EDIFIER", model_code="G7000")
    # 另一品牌有 5 字符型号，不能被误匹配
    _seed(db, brand_code="OTHER", model_code="HALO1")

    item_name = "漫步者 EDIFIERHalo Soundbar桌面蓝牙音箱游戏电脑音响"
    clean_job_id = _seed_clean_row(db, brand_raw="漫步者", item_name=item_name)
    db.commit()

    run_match(db, clean_job_id)

    result = db.query(MatchResult).filter(MatchResult.clean_job_id == clean_job_id).first()
    assert result is not None
    assert result.match_status == "pending", (
        f"期望 pending，实际 {result.match_status}，model_id={result.model_id}"
    )
    assert result.model_id is None


def test_model_code_in_item_name_should_match(db):
    """model_code 出现在商品名中 → matched，match_source=s1。"""
    _seed(db, brand_code="EDIFIER", model_code="G7000", brand_name="漫步者")
    item_name = "漫步者 EDIFIER G7000 回音壁"
    clean_job_id = _seed_clean_row(db, brand_raw="漫步者", item_name=item_name)
    db.commit()

    run_match(db, clean_job_id)

    result = db.query(MatchResult).filter(MatchResult.clean_job_id == clean_job_id).first()
    assert result.match_status == "matched"
    assert result.match_source == "s1"
    assert result.model_id is not None


def test_candidates_are_limited_to_clean_job_category(db):
    """候选型号只应来自当前清洗任务品类，避免跨品类同码误候选。"""
    in_category = _seed(
        db,
        brand_code="HKMW",
        model_code="SJCAM",
        brand_name="HKMW",
        category_name="action_cameras",
    )
    other_category = _seed(
        db,
        brand_code="HKMW",
        model_code="LOCK-X1",
        brand_name="HKMW",
        model_name="SJCAM",
        category_name="smart_locks",
    )

    item_name = "HKMW索尼机（SOYN）同款SJCAM速影运动相机"
    clean_job_id = _seed_clean_row(db, brand_raw="HKMW", item_name=item_name)
    job = db.query(CleanJobRecord).filter(CleanJobRecord.id == clean_job_id).first()
    job.category_code = "action_cameras"
    db.commit()

    run_match(db, clean_job_id)

    result = db.query(MatchResult).filter(MatchResult.clean_job_id == clean_job_id).first()
    assert result.model_id == in_category.id

    candidate_model_ids = {
        candidate.model_id
        for candidate in db.query(MatchResultCandidate)
        .filter(MatchResultCandidate.match_result_id == result.id)
        .all()
    }
    assert in_category.id in candidate_model_ids
    assert other_category.id not in candidate_model_ids


def test_s4_fires_when_no_brand_identified(db):
    """无品牌线索时，S4 长码兜底应生效。"""
    _seed(db, brand_code="UNKNOWN", model_code="HALO1X", brand_name="unknown_brand")
    # 商品名不含任何品牌，但含有 5+ 字符型号码
    item_name = "某款 HALO1X 蓝牙音箱"
    clean_job_id = _seed_clean_row(db, brand_raw=None, item_name=item_name)
    db.commit()

    run_match(db, clean_job_id)

    result = db.query(MatchResult).filter(MatchResult.clean_job_id == clean_job_id).first()
    assert result.match_status == "matched"
    assert result.match_source == "s4"


def test_match_source_s2(db):
    """brand_code 出现在 item_name 中（不在 brand_raw 中）→ match_source=s2。"""
    _seed(db, brand_code="PHILIPS", model_code="HTL3320", brand_name="飞利浦")
    # brand_raw 为空，item_name 含 brand_code "PHILIPS" 和型号 "HTL3320"
    item_name = "飞利浦 PHILIPS HTL3320 回音壁"
    clean_job_id = _seed_clean_row(db, brand_raw=None, item_name=item_name)
    db.commit()

    run_match(db, clean_job_id)

    result = db.query(MatchResult).filter(MatchResult.clean_job_id == clean_job_id).first()
    assert result.match_status == "matched"
    assert result.match_source == "s2"


def test_s2_prefix_pruning_finds_single_char_brand_code(db):
    """S2 前缀剪枝不能漏掉单字符品牌码（1-gram 索引，回归）。"""
    _seed(db, brand_code="X", model_code="X100", brand_name="X牌")
    clean_job_id = _seed_clean_row(db, brand_raw=None, item_name="X100 蓝牙音箱")
    db.commit()

    run_match(db, clean_job_id)

    result = db.query(MatchResult).filter(MatchResult.clean_job_id == clean_job_id).first()
    assert result.match_status == "matched"
    assert result.match_source == "s2"


def test_s3_prefix_pruning_finds_multi_word_brand_name(db):
    """S3 前缀剪枝不能漏掉含空格的多词品牌名（回归）。"""
    _seed(db, brand_code="ZZZ", model_code="AB200", brand_name="AB SUPER")
    clean_job_id = _seed_clean_row(db, brand_raw=None, item_name="AB SUPER AB200 蓝牙音箱")
    db.commit()

    run_match(db, clean_job_id)

    result = db.query(MatchResult).filter(MatchResult.clean_job_id == clean_job_id).first()
    assert result.match_status == "matched"
    assert result.match_source == "s3"


def test_s3_prefix_pruning_finds_chinese_brand_name(db):
    """S3 前缀剪枝对中文品牌名（双字符 gram）同样生效（回归）。"""
    _seed(db, brand_code="CHBRX", model_code="CHBR200", brand_name="中国品牌")
    clean_job_id = _seed_clean_row(db, brand_raw=None, item_name="中国品牌 CHBR200 蓝牙音箱")
    db.commit()

    run_match(db, clean_job_id)

    result = db.query(MatchResult).filter(MatchResult.clean_job_id == clean_job_id).first()
    assert result.match_status == "matched"
    assert result.match_source == "s3"


def test_alias_match_within_brand(db):
    """别名出现在 item_name 中，应命中对应型号（品牌内匹配）。"""
    m = _seed(db, brand_code="EDIFIER", brand_name="漫步者", model_code="B2-PRO")
    alias = ModelAlias(model_id=m.id, alias_code="B2PRO")
    db.add(alias)

    item_name = "漫步者 EDIFIER B2PRO 回音壁蓝牙音箱"
    clean_job_id = _seed_clean_row(db, brand_raw="漫步者", item_name=item_name)
    db.commit()

    run_match(db, clean_job_id)

    result = db.query(MatchResult).filter(MatchResult.clean_job_id == clean_job_id).first()
    assert result.match_status == "matched", f"期望 matched，实际 {result.match_status}"
    assert result.model_id == m.id


def test_alias_not_cross_brand(db):
    """别名不跨品牌匹配：品牌B的商品不应命中品牌A的别名。"""
    m_a = _seed(db, brand_code="BRAND_A", brand_name="品牌A", model_code="X100")
    alias = ModelAlias(model_id=m_a.id, alias_code="X100ALIAS")
    db.add(alias)

    _seed(db, brand_code="BRAND_B", brand_name="品牌B", model_code="Y200")
    item_name = "品牌B BRAND_B X100ALIAS 音箱"
    clean_job_id = _seed_clean_row(db, brand_raw="品牌B", item_name=item_name)
    db.commit()

    run_match(db, clean_job_id)

    result = db.query(MatchResult).filter(MatchResult.clean_job_id == clean_job_id).first()
    assert result.match_status == "pending", f"期望 pending，实际 {result.match_status}"


# ── S0.5 显式规则 + brand_identified 测试 ───────────────────────

def test_s05_contains_rule_matches(db):
    """S0.5 contains 规则命中时 match_source 为 s0.5"""
    model, job = _setup_base(db)
    db.add(MatchRule(keyword="HT-A7000", match_type="contains", model_id=model.id, priority=10))
    db.commit()

    run_match(db, job.id)

    result = db.query(MatchResult).filter(MatchResult.clean_job_id == job.id).first()
    assert result is not None
    assert result.match_source == "s0.5"
    assert result.model_id == model.id
    assert result.match_status == "matched"


def test_s05_exact_rule_requires_full_match(db):
    """S0.5 exact 规则只在 item_name 完全等于关键词时命中"""
    model, job = _setup_base(db)
    # exact 规则，但 item_name 只是包含，不完全等于
    db.add(MatchRule(keyword="HT-A7000", match_type="exact", model_id=model.id, priority=10))
    db.commit()

    run_match(db, job.id)

    result = db.query(MatchResult).filter(MatchResult.clean_job_id == job.id).first()
    # 不应命中 exact 规则（item_name 是"索尼 HT-A7000 回音壁"，不等于"HT-A7000"）
    assert result.match_source != "s0.5"


def test_s05_inactive_rule_ignored(db):
    """禁用的规则不参与匹配"""
    model, job = _setup_base(db)
    db.add(MatchRule(keyword="HT-A7000", match_type="contains", model_id=model.id, priority=10, is_active=0))
    db.commit()

    run_match(db, job.id)

    result = db.query(MatchResult).filter(MatchResult.clean_job_id == job.id).first()
    assert result.match_source != "s0.5"


def test_brand_identified_false_when_brand_unknown(db):
    """品牌完全无法识别时 brand_identified=0"""
    model = ModelRecord(brand_code="SONY", model_code="HT-A7000", brand_name="Sony")
    db.add(model)
    f = UploadFileRecord(filename="t.xlsx", platform="jd", month_range="202507", row_count=1)
    db.add(f)
    db.flush()

    raw = RawDataRecord(
        file_id=f.id, platform="jd", month=202507,
        item_name="未知品牌音箱XY999", brand_raw="未知品牌",
        item_id="002", sales_qty=1, price=99,
    )
    db.add(raw)
    db.flush()

    job = CleanJobRecord(file_ids=[f.id], rules={}, status="done", row_in=1, row_out=1)
    db.add(job)
    db.flush()

    cleaned = CleanedDataRecord(
        raw_data_id=raw.id, clean_job_id=job.id,
        platform="jd", month=202507,
        item_name="未知品牌音箱XY999", brand_raw="未知品牌",
        item_id="002", sales_qty=1, price=99, brand_std="未知品牌",
    )
    db.add(cleaned)
    db.commit()

    run_match(db, job.id)

    result = db.query(MatchResult).filter(MatchResult.clean_job_id == job.id).first()
    assert result.brand_identified == 0


# ── S0 url_brand_hint 测试 ──────────────────────────────────────


def test_s0_url_brand_hint_pending_skips_s4(db):
    """
    URL 在 item_url_mappings 中有 brand_code 但无 model_id：
    - brand_identified=1（品牌已由 URL 映射确认）
    - match_status=pending（该品牌下无型号命中）
    - 不走 S4：OTHER/NOMATCH12345 不应被误匹配
    """
    from app.models.schemas import ItemUrlMapping

    _seed(db, brand_code="LANBIAO", model_code="LB-2023", brand_name="岚比鸥")
    _seed(db, brand_code="OTHER", model_code="NOMATCH12345")  # S4 候选，不应命中

    db.add(ItemUrlMapping(enablement_auto=0, data_year=2025, data_month=6,
        platform="tmall", item_id="909868962326",
        item_url="https://detail.tmall.com/item.htm?id=909868962326",
        brand_code="LANBIAO", model_id=None,
    ))

    upload = UploadFileRecord(filename="t.xlsx", platform="tmall", month_range="202507", row_count=1)
    db.add(upload)
    db.flush()

    raw = RawDataRecord(
        file_id=upload.id, platform="tmall", month=202507,
        item_name="岚比鸥 蓝牙耳机 新款",
        brand_raw="岚比鸥",
        item_id="909868962326",
        item_url="https://detail.tmall.com/item.htm?id=909868962326",
    )
    db.add(raw)
    db.flush()

    job = CleanJobRecord(file_ids=[upload.id], rules={}, status="done", row_in=1, row_out=1)
    db.add(job)
    db.flush()

    cleaned = CleanedDataRecord(
        raw_data_id=raw.id, clean_job_id=job.id,
        platform="tmall", month=202507,
        item_name="岚比鸥 蓝牙耳机 新款",
        brand_raw="岚比鸥",
        item_id="909868962326",
        item_url="https://detail.tmall.com/item.htm?id=909868962326",
    )
    db.add(cleaned)
    db.commit()

    run_match(db, job.id)

    result = db.query(MatchResult).filter(MatchResult.clean_job_id == job.id).first()
    assert result.brand_identified == 1, "品牌应由 URL 映射识别"
    assert result.match_status == "pending", f"期望 pending，实际 {result.match_status}"
    assert result.model_id is None
    assert result.match_source != "s4", "有品牌线索时不应走 S4 兜底"


def test_s0_url_brand_hint_with_model_match(db):
    """
    URL 在 item_url_mappings 中有 brand_code 但无 model_id，
    且 item_name 含型号码 → text_only（URL 待确认），brand_identified=1。
    """
    from app.models.schemas import ItemUrlMapping

    model = _seed(db, brand_code="LANBIAO", model_code="LB-X1", brand_name="岚比鸥")

    db.add(ItemUrlMapping(enablement_auto=0, data_year=2025, data_month=6,
        platform="tmall", item_id="111222333",
        item_url="https://detail.tmall.com/item.htm?id=111222333",
        brand_code="LANBIAO", model_id=None,
    ))

    upload = UploadFileRecord(filename="t.xlsx", platform="tmall", month_range="202507", row_count=1)
    db.add(upload)
    db.flush()

    raw = RawDataRecord(
        file_id=upload.id, platform="tmall", month=202507,
        item_name="岚比鸥 LB-X1 真无线耳机",
        brand_raw="岚比鸥",
        item_id="111222333",
        item_url="https://detail.tmall.com/item.htm?id=111222333",
    )
    db.add(raw)
    db.flush()

    job = CleanJobRecord(file_ids=[upload.id], rules={}, status="done", row_in=1, row_out=1)
    db.add(job)
    db.flush()

    cleaned = CleanedDataRecord(
        raw_data_id=raw.id, clean_job_id=job.id,
        platform="tmall", month=202507,
        item_name="岚比鸥 LB-X1 真无线耳机",
        brand_raw="岚比鸥",
        item_id="111222333",
        item_url="https://detail.tmall.com/item.htm?id=111222333",
    )
    db.add(cleaned)
    db.commit()

    run_match(db, job.id)

    result = db.query(MatchResult).filter(MatchResult.clean_job_id == job.id).first()
    assert result.match_status == "text_only", f"期望 text_only，实际 {result.match_status}"
    assert result.model_id == model.id
    assert result.brand_identified == 1
    assert result.match_source == "s1"


def test_load_match_context_filters_by_category(db):
    """给定 category_code 时，valid_model_ids 只包含该品类的型号。"""
    from app.services.matcher import _load_match_context
    from app.models.schemas import ModelRecord

    cam = ModelRecord(brand_code="DJI", model_code="Osmo-6", category_code="camera")
    lock = ModelRecord(brand_code="KDLK", model_code="X1", category_code="smartlock")
    db.add_all([cam, lock])
    db.commit()

    ctx = _load_match_context(db, "camera")
    assert cam.id in ctx.valid_model_ids
    assert lock.id not in ctx.valid_model_ids

    ctx_all = _load_match_context(db, None)
    assert cam.id in ctx_all.valid_model_ids
    assert lock.id in ctx_all.valid_model_ids


# ── run_match_for_result 单条匹配测试 ──────────────────────────


def test_run_match_for_result_hits_url_mapping(db):
    """单条重跑：目标品类下 URL 映射有命中，状态应转为 url_matched。"""
    from app.services.matcher import run_match_for_result
    from app.models.schemas import (
        ModelRecord, UploadFileRecord, RawDataRecord, CleanJobRecord,
        MatchResult, ItemUrlMapping,
    )

    model = ModelRecord(brand_code="DJI", model_code="Osmo-Nano", category_code="camera")
    db.add(model)
    db.flush()

    upload = UploadFileRecord(filename="t.xlsx", status="done")
    db.add(upload)
    db.flush()

    cj = CleanJobRecord(file_ids=[upload.id], status="done", category_code="camera")
    db.add(cj)
    db.flush()

    raw = RawDataRecord(
        file_id=upload.id, item_name="Osmo Nano 相机", brand_raw="DJI",
        platform="jd", item_id="jd-osmo-1",
        item_url="https://item.jd.com/jd-osmo-1.html",
    )
    db.add(raw)
    db.flush()

    db.add(ItemUrlMapping(enablement_auto=0, platform="jd", item_id="jd-osmo-1", model_id=model.id))

    mr = MatchResult(
        clean_job_id=cj.id, raw_data_id=raw.id,
        match_status="pending", matched_by="auto",
    )
    db.add(mr)
    db.commit()

    result = run_match_for_result(db, mr.id)
    assert result.match_status == "url_matched"
    assert result.model_id == model.id
    assert result.match_source == "s0"


def test_run_match_for_result_no_hit_stays_pending(db):
    """单条重跑：目标品类下没有可命中的型号，应保持 pending。"""
    from app.services.matcher import run_match_for_result
    from app.models.schemas import (
        UploadFileRecord, RawDataRecord, CleanJobRecord, MatchResult,
    )

    upload = UploadFileRecord(filename="t2.xlsx", status="done")
    db.add(upload)
    db.flush()
    cj = CleanJobRecord(file_ids=[upload.id], status="done", category_code="camera")
    db.add(cj)
    db.flush()
    raw = RawDataRecord(
        file_id=upload.id, item_name="不明配件", brand_raw="Unknown",
        platform="jd", item_id="jd-x-1",
    )
    db.add(raw)
    db.flush()
    mr = MatchResult(
        clean_job_id=cj.id, raw_data_id=raw.id,
        match_status="pending", matched_by="auto",
    )
    db.add(mr)
    db.commit()

    result = run_match_for_result(db, mr.id)
    assert result.match_status == "pending"
    assert result.model_id is None


def test_run_match_for_result_ignores_out_of_category_models(db):
    """目标 clean_job 品类为 camera，即使数据库里存在其他品类的完全同名型号，也不应匹配。"""
    from app.services.matcher import run_match_for_result
    from app.models.schemas import (
        ModelRecord, UploadFileRecord, RawDataRecord,
        CleanJobRecord, MatchResult,
    )

    lock = ModelRecord(brand_code="KDLK", model_code="X1PRO", category_code="smartlock")
    db.add(lock)
    db.flush()

    upload = UploadFileRecord(filename="t3.xlsx", status="done")
    db.add(upload)
    db.flush()
    cj = CleanJobRecord(file_ids=[upload.id], status="done", category_code="camera")
    db.add(cj)
    db.flush()
    raw = RawDataRecord(
        file_id=upload.id, item_name="KDLK X1PRO 门锁", brand_raw="KDLK",
        platform="jd", item_id="jd-lock-1",
    )
    db.add(raw)
    db.flush()
    mr = MatchResult(
        clean_job_id=cj.id, raw_data_id=raw.id,
        match_status="pending", matched_by="auto",
    )
    db.add(mr)
    db.commit()

    result = run_match_for_result(db, mr.id)
    assert result.match_status == "pending"
    assert result.model_id is None


# ── S0 复用"型号码为空"的品牌占位型号（跨任务确认结果复用） ───────


def test_s0_reuses_url_mapping_to_brand_only_model(db):
    """
    URL 映射指向型号码为空、但品牌正常且 active 的占位型号（本品类）：
    即使文本匹配（S1-S4）认不出型号，也应通过 S0 直接复用为 url_matched，
    等价于上一任务的人工确认结果。
    """
    from app.models.schemas import ItemUrlMapping

    model = ModelRecord(
        brand_code="小米", model_code=None, brand_name="小米",
        category_code="video_doorbell",
    )
    db.add(model)
    db.flush()

    db.add(ItemUrlMapping(enablement_auto=0, data_year=2026, data_month=8,
        platform="jd", item_id="100193155629",
        item_url="https://item.jd.com/100193155629.html",
        model_id=model.id, brand_code="小米",
    ))

    item_name = "小米智能门铃4 可视门铃300万+100万双摄家用监控摄像头"
    clean_job_id = _seed_clean_row_with_url(
        db, brand_raw="小米", item_name=item_name,
        item_id="100193155629", item_url="https://item.jd.com/100193155629.html",
    )
    db.commit()

    run_match(db, clean_job_id)

    result = db.query(MatchResult).filter(MatchResult.clean_job_id == clean_job_id).first()
    assert result is not None
    assert result.match_status == "url_matched", f"期望 url_matched，实际 {result.match_status}"
    assert result.model_id == model.id
    assert result.match_source == "s0"


def test_s0_reuses_url_mapping_to_other_brand_model(db):
    """明确维护的「其他」品牌链接映射允许直接沿用，即使型号码为空。"""
    from app.models.schemas import ItemUrlMapping

    model = ModelRecord(
        brand_code="其他", model_code=None, brand_name="其他",
        category_code="video_doorbell",
    )
    db.add(model)
    db.flush()

    db.add(ItemUrlMapping(enablement_auto=0, data_year=2026, data_month=8,
        platform="jd", item_id="100193155630",
        item_url="https://item.jd.com/100193155630.html",
        model_id=model.id, brand_code="其他",
    ))

    clean_job_id = _seed_clean_row_with_url(
        db, brand_raw="其他", item_name="无品牌可视门铃",
        item_id="100193155630", item_url="https://item.jd.com/100193155630.html",
    )
    db.commit()

    run_match(db, clean_job_id)

    result = db.query(MatchResult).filter(MatchResult.clean_job_id == clean_job_id).first()
    assert result is not None
    assert result.match_status == "url_matched"
    assert result.model_id == model.id
    assert result.match_source == "s0"


def test_s0_skips_url_mapping_to_out_of_category_brand_only_model(db):
    """占位型号属于其他品类时不应复用（品类限定，避免跨品类误匹配）。"""
    from app.models.schemas import ItemUrlMapping

    model = ModelRecord(
        brand_code="小米", model_code=None, brand_name="小米",
        category_code="headphone",
    )
    db.add(model)
    db.flush()

    db.add(ItemUrlMapping(enablement_auto=0, data_year=2026, data_month=8,
        platform="jd", item_id="100193155631",
        item_url="https://item.jd.com/100193155631.html",
        model_id=model.id, brand_code="小米",
    ))

    # 任务是 video_doorbell，而占位型号属于 headphone
    clean_job_id = _seed_clean_row_with_url(
        db, brand_raw="小米", item_name="小米智能门铃4 可视门铃",
        item_id="100193155631", item_url="https://item.jd.com/100193155631.html",
    )
    db.commit()

    run_match(db, clean_job_id)

    result = db.query(MatchResult).filter(MatchResult.clean_job_id == clean_job_id).first()
    assert result is not None
    assert result.match_status == "pending", f"期望 pending，实际 {result.match_status}"
    assert result.model_id is None


def _seed_history_row(db, *, item_id, model_id, category_code, month="2026-09", platform="jd"):
    from app.models.schemas import HistoricalMapping

    year, month_num = (int(part) for part in month.split("-"))
    history = HistoricalMapping(
        platform=platform,
        item_id=item_id,
        item_url=f"https://item.jd.com/{item_id}.html",
        item_name="充电宝",
        item_name_norm="充电宝",
        year=year,
        month_num=month_num,
        month=month,
        category_code=category_code,
        model_id=model_id,
        match_key_type="item_id",
        raw_payload={},
    )
    db.add(history)
    db.flush()
    return history


def test_s0_history_skips_other_category_records(db):
    """历史记录明确属于其他品类时不参与本任务的 S0.2 命中。"""
    model = _seed(db, brand_code="ANKER", model_code="A1", category_name="power_bank")
    clean_job_id = _seed_clean_row_with_url(
        db, brand_raw="ANKER", item_name="充电宝",
        item_id="H1", item_url="https://item.jd.com/H1.html",
        platform="jd", month=202610, category_code="power_bank",
    )
    _seed_history_row(db, item_id="H1", model_id=model.id, category_code="smartwatch")
    db.commit()

    run_match(db, clean_job_id)

    result = db.query(MatchResult).filter(MatchResult.clean_job_id == clean_job_id).first()
    assert result is not None
    assert result.match_status == "pending", f"期望 pending，实际 {result.match_status}"
    assert result.model_id is None


def test_s0_history_allows_records_without_category(db):
    """历史记录未标注品类时仍按原有逻辑参与命中，避免误伤早期导入数据。"""
    model = _seed(db, brand_code="ANKER", model_code="A1", category_name="power_bank")
    clean_job_id = _seed_clean_row_with_url(
        db, brand_raw="ANKER", item_name="充电宝",
        item_id="H2", item_url="https://item.jd.com/H2.html",
        platform="jd", month=202610, category_code="power_bank",
    )
    _seed_history_row(db, item_id="H2", model_id=model.id, category_code=None)
    db.commit()

    run_match(db, clean_job_id)

    result = db.query(MatchResult).filter(MatchResult.clean_job_id == clean_job_id).first()
    assert result is not None
    assert result.match_status == "matched", f"期望 matched，实际 {result.match_status}"
    assert result.model_id == model.id
    assert result.match_source == "historical"


def test_history_hit_without_model_falls_through_to_later_stages(db):
    """历史命中但没有可用型号时，应继续走 S0.5/S1-S4，而不是直接 pending。"""
    from app.models.schemas import MatchRule

    model = _seed(db, brand_code="ANKER", model_code="A1", category_name="power_bank")
    db.add(MatchRule(keyword="充电宝", match_type="contains", model_id=model.id, priority=1, is_active=1))
    clean_job_id = _seed_clean_row_with_url(
        db, brand_raw="ANKER", item_name="ANKER 充电宝",
        item_id="H3", item_url="https://item.jd.com/H3.html",
        platform="jd", month=202610, category_code="power_bank",
    )
    _seed_history_row(db, item_id="H3", model_id=None, category_code="power_bank")
    db.commit()

    run_match(db, clean_job_id)

    result = db.query(MatchResult).filter(MatchResult.clean_job_id == clean_job_id).first()
    assert result is not None
    assert result.match_status == "matched"
    assert result.model_id == model.id
    assert result.match_source == "s0.5"


def test_history_allows_active_model_with_empty_model_code(db):
    """历史记录关联到空型号码的真实型号时，应能算历史命中。"""
    model = ModelRecord(
        brand_code="ANKER", brand_name="ANKER",
        model_code=None, model_name="A1287",
        category_code="power_bank", status="active",
    )
    db.add(model)
    db.flush()
    clean_job_id = _seed_clean_row_with_url(
        db, brand_raw="ANKER", item_name="ANKER 充电宝",
        item_id="H4", item_url="https://item.jd.com/H4.html",
        platform="jd", month=202610, category_code="power_bank",
    )
    _seed_history_row(db, item_id="H4", model_id=model.id, category_code="power_bank")
    db.commit()

    run_match(db, clean_job_id)

    result = db.query(MatchResult).filter(MatchResult.clean_job_id == clean_job_id).first()
    assert result is not None
    assert result.match_status == "matched"
    assert result.model_id == model.id
    assert result.match_source == "historical"


def test_history_does_not_match_pending_placeholder_model(db):
    """「待补型号」占位记录不能被算成历史匹配。"""
    model = ModelRecord(
        brand_code="ANKER", brand_name="ANKER",
        model_code="待补型号-power_bank", model_name="待补型号",
        category_code="power_bank", status="active",
    )
    db.add(model)
    db.flush()
    clean_job_id = _seed_clean_row_with_url(
        db, brand_raw="ANKER", item_name="ANKER 充电宝",
        item_id="H5", item_url="https://item.jd.com/H5.html",
        platform="jd", month=202610, category_code="power_bank",
    )
    _seed_history_row(db, item_id="H5", model_id=model.id, category_code="power_bank")
    db.commit()

    run_match(db, clean_job_id)

    result = db.query(MatchResult).filter(MatchResult.clean_job_id == clean_job_id).first()
    assert result is not None
    assert result.match_status == "pending"
    assert result.model_id is None

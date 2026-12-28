from datetime import datetime
from typing import Optional
from sqlalchemy import (
    Boolean, Column, Integer, String, Numeric, Text, DateTime,
    ForeignKey, JSON, SmallInteger, UniqueConstraint, CheckConstraint, Enum, Index, Computed
)
from sqlalchemy.orm import relationship, validates
from sqlalchemy.dialects.mysql import DATETIME as MySQLDateTime
from pydantic import BaseModel, Field, field_serializer, field_validator
from app.models.database import Base
from app.services.data_period import normalize_week
from app.utils.text_utils import title_key
from app.utils.time_utils import format_beijing_datetime


# ─────────────────────────── ORM Models ───────────────────────────

class UploadFileRecord(Base):
    __tablename__ = "upload_files"

    id = Column(Integer, primary_key=True, index=True)
    filename = Column(String(255), nullable=False)
    stored_filename = Column(String(255), nullable=True, comment='原件存储名；空值兼容旧版按原文件名保存')
    platform = Column(String(50))           # JD / TM / TB
    period_type = Column(String(10), nullable=False, default="month", server_default="month")
    weeks = Column(JSON, nullable=True)
    month_range = Column(String(20))        # e.g. "202507-202509"
    row_count = Column(Integer, default=0)
    status = Column(String(20), default="done")  # pending/processing/done/error
    template_id  = Column(Integer,       nullable=True)
    batch_key    = Column(String(64),    nullable=True, index=True, comment='一次批量确认入库的批次标识')
    data_region  = Column(String(20),    nullable=True, comment='domestic/overseas')
    country_code = Column(String(8),     nullable=True, index=True, comment='ISO 国家码，如 US/DE/JP')
    data_year    = Column(SmallInteger,  nullable=True, comment='数据年份')
    data_month   = Column(SmallInteger,  nullable=True, comment='数据月份 1-12')
    uploaded_at  = Column(DateTime,      default=datetime.utcnow)

    raw_data = relationship("RawDataRecord", back_populates="file", cascade="save-update, merge")


class UploadDownloadJob(Base):
    __tablename__ = "upload_download_jobs"

    id = Column(Integer, primary_key=True, index=True)
    file_id = Column(Integer, ForeignKey("upload_files.id"), nullable=False, index=True)
    status = Column(String(20), default="pending")  # pending/running/done/error
    progress = Column(SmallInteger, default=0)
    filename = Column(String(255), nullable=False)
    download_token = Column(String(64), nullable=True, index=True)
    error_msg = Column(Text, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    finished_at = Column(DateTime, nullable=True)

    file = relationship("UploadFileRecord")


class Country(Base):
    """国家与币种主数据。master 维护，上传时选择。"""
    __tablename__ = "countries"
    __table_args__ = (
        UniqueConstraint("code", name="uq_countries_code"),
    )

    id              = Column(Integer, primary_key=True, index=True)
    code            = Column(String(8), nullable=False, index=True, comment='ISO 国家码，如 CN/US/DE/JP')
    name_cn         = Column(String(64), nullable=False)
    name_en         = Column(String(128), nullable=True)
    currency_code   = Column(String(8), nullable=False, comment='币种，如 CNY/USD/EUR')
    currency_symbol = Column(String(8), nullable=True)
    region          = Column(String(16), nullable=False, default="overseas", comment='domestic/overseas')
    is_active       = Column(SmallInteger, nullable=False, default=1)
    sort_order      = Column(Integer, nullable=False, default=100)
    created_at      = Column(DateTime, default=datetime.utcnow)
    updated_at      = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class ExchangeRate(Base):
    """国家当前汇率：1 单位该国币种 = rate_to_cny 元人民币。"""
    __tablename__ = "exchange_rates"
    __table_args__ = (
        UniqueConstraint("country_code", name="uq_fx_country"),
    )

    id            = Column(Integer, primary_key=True, index=True)
    country_code  = Column(String(8), nullable=False, index=True)
    currency_code = Column(String(8), nullable=False)
    rate_to_cny   = Column(Numeric(18, 8), nullable=False)
    source        = Column(String(32), nullable=False, default="manual")
    operator      = Column(String(100), nullable=True)
    remark        = Column(String(500), nullable=True)
    created_at    = Column(DateTime, default=datetime.utcnow)
    updated_at    = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class MonthlyExchangeRate(Base):
    """1 unit of original currency to USD/CNY, latest per platform and country."""
    __tablename__ = "monthly_exchange_rates"
    __table_args__ = (
        UniqueConstraint("platform", "country_code", "month", name="uq_monthly_fx_platform_country_month"),
        Index("ix_monthly_fx_lookup", "platform", "country_code", "month"),
    )
    id = Column(Integer, primary_key=True)
    platform = Column(String(50), nullable=False)
    country_code = Column(String(8), nullable=False)
    month = Column(Integer, nullable=False)
    currency_code = Column(String(8), nullable=False)
    rate_to_usd = Column(Numeric(18, 8), nullable=False)
    rate_to_cny = Column(Numeric(18, 8), nullable=False)
    operator = Column(String(100), nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class TranslationCache(Base):
    """商品名称翻译缓存。"""
    __tablename__ = "translation_cache"
    __table_args__ = (
        UniqueConstraint("source_hash", "target_lang", "provider", name="uq_translation_cache"),
        Index("idx_translation_cache_hash", "source_hash"),
    )

    id              = Column(Integer, primary_key=True, autoincrement=True)
    source_hash     = Column(String(64), nullable=False)
    source_text     = Column(Text, nullable=True)
    source_lang     = Column(String(16), nullable=False, default="auto")
    target_lang     = Column(String(16), nullable=False, default="zh-CN")
    provider        = Column(String(32), nullable=False)
    translated_text = Column(Text, nullable=False)
    created_at      = Column(DateTime, default=datetime.utcnow)
    updated_at      = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class RawDataRecord(Base):
    __tablename__ = "raw_data"
    # Upload deduplication probes (item_id, month, platform) for every batch.
    # Keep this index explicit in ORM metadata so fresh databases and tests
    # receive the same lookup plan as migrated production databases.
    # idx_raw_data_month_platform lets 待入清洗队列的按月/平台聚合走覆盖索引，
    # 不再为取 month/platform 回表读取整行（raw_data 含多个 TEXT 宽字段）。
    __table_args__ = (
        UniqueConstraint("country_code", "item_id", "month", "platform", "week_of_month", name="uq_raw_dedup"),
        Index("idx_raw_dedup_lookup", "country_code", "item_id", "month", "platform", "week_of_month"),
        Index("idx_raw_data_month_platform", "month", "platform", "week_of_month"),
        # Same-title preview joins by clean_job_id -> raw_data_id and then
        # looks up the normalized title.  Keep this index narrow enough for
        # utf8mb4 while retaining the complete value for residual equality.
        Index("idx_raw_data_item_name_norm", "item_name_norm", "id", mysql_length={"item_name_norm": 255}),
    )

    id = Column(Integer, primary_key=True, index=True)
    file_id = Column(Integer, ForeignKey("upload_files.id"), nullable=False)
    country_code = Column(String(8), nullable=True, index=True, comment='ISO 国家码，如 US/DE/JP')
    source_category_code = Column(String(50), nullable=True, index=True, comment='文件名识别出的品类码')
    source_category_name = Column(String(200), nullable=True, comment='文件名识别出的品类名称')
    platform = Column(String(50))
    month = Column(Integer)                 # 202507
    week = Column(String(50))
    week_of_month = Column(Integer, nullable=False, default=0, server_default="0")
    category_lv0 = Column(String(100))
    category_lv1 = Column(String(100))
    category_lv2 = Column(String(100))
    category_lv3 = Column(String(100))
    category_lv4 = Column(String(100))
    category_lv5 = Column(String(100))
    item_id = Column(String(100))
    item_name = Column(Text)
    # Python's title_key() is deliberately used instead of a DB collation or
    # regexp expression so full-width punctuation/casefold semantics stay
    # identical between matching and the same-title review UI.
    item_name_norm = Column(String(1000), nullable=True, comment="title_key(item_name) for same-title lookup")
    item_image = Column(Text)
    item_url = Column(Text)
    ref_price = Column(Numeric(12, 2))
    brand_raw = Column(String(200))
    shop_name = Column(String(200))
    sales_qty = Column(Integer)
    sales_amount = Column(Numeric(14, 2))
    price = Column(Numeric(12, 2))
    price_raw = Column(Text, nullable=True, comment="快手商品价格原文，兼容具体价格及区间")
    brand_std = Column(String(100))
    model_std = Column(String(100))
    extra_data = Column(JSON)
    created_at = Column(DateTime, default=datetime.utcnow)

    @validates("item_name")
    def _populate_item_name_norm(self, _key, value):
        self.item_name_norm = title_key(value) or None
        return value

    file = relationship("UploadFileRecord", back_populates="raw_data")


class CleanJobRecord(Base):
    __tablename__ = "clean_jobs"

    id = Column(Integer, primary_key=True, index=True)
    file_ids = Column(JSON)                 # list of file_id
    rules = Column(JSON)
    status = Column(String(20), default="done")
    row_in = Column(Integer, default=0)
    row_out = Column(Integer, default=0)
    row_filtered = Column(Integer, default=0)
    # NULL means historical duplicate decisions were not recorded completely.
    row_duplicated = Column(Integer, nullable=True)
    dispatch_batch_id = Column(Integer, nullable=True)
    dispatch_category_code = Column(String(50), nullable=True)
    task_name = Column(String(200), nullable=True)
    category_code = Column(String(50), nullable=True, index=True)
    platform = Column(String(50), nullable=True, index=True)
    week_of_month = Column(Integer, nullable=False, default=0, server_default="0", index=True)
    source_scope = Column(JSON, nullable=True)
    progress = Column(Integer, default=0, nullable=False)
    progress_stage = Column(String(30), nullable=True)
    error_msg = Column(Text, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    cleaned_data = relationship("CleanedDataRecord", back_populates="job", cascade="all, delete-orphan")
    snapshot_items = relationship("CleanJobItemRecord", back_populates="job", cascade="all, delete-orphan")


class CleanJobItemRecord(Base):
    __tablename__ = "clean_job_items"
    __table_args__ = (
        UniqueConstraint("raw_data_id", "category_code", name="uq_clean_job_item_raw_category"),
        Index("idx_clean_job_items_job", "clean_job_id"),
        Index("idx_clean_job_items_category_platform", "category_code", "platform"),
    )

    id = Column(Integer, primary_key=True, index=True)
    clean_job_id = Column(Integer, ForeignKey("clean_jobs.id", ondelete="CASCADE"), nullable=False)
    raw_data_id = Column(Integer, ForeignKey("raw_data.id"), nullable=False)
    category_code = Column(String(50), nullable=False)
    platform = Column(String(50), nullable=True)
    dispatch_batch_id = Column(Integer, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)

    job = relationship("CleanJobRecord", back_populates="snapshot_items")


class CleanTaskRun(Base):
    """持久化清洗队列；进度独立于清洗产物的长事务。"""
    __tablename__ = "clean_task_runs"
    __table_args__ = (Index("idx_clean_runs_queue", "state", "queued_at", "id"),)

    id = Column(Integer, primary_key=True)
    clean_job_id = Column(Integer, ForeignKey("clean_jobs.id", ondelete="CASCADE"), nullable=False, unique=True)
    state = Column(String(20), nullable=False, default="queued")
    stage = Column(String(30), nullable=False, default="排队中")
    processed = Column(Integer, nullable=False, default=0)
    total = Column(Integer, nullable=False, default=0)
    worker_token = Column(String(36), nullable=True)
    mode = Column(String(20), nullable=False, default="full", server_default="full")
    snapshot_start_id = Column(Integer, nullable=True)
    snapshot_end_id = Column(Integer, nullable=True)
    input_count = Column(Integer, nullable=False, default=0, server_default="0")
    # Preserve FIFO ordering when a retry and a new submission share a second.
    queued_at = Column(DateTime().with_variant(MySQLDateTime(fsp=6), "mysql"), nullable=False, default=datetime.utcnow)
    started_at = Column(DateTime, nullable=True)
    finished_at = Column(DateTime, nullable=True)


class CleanDuplicateRecord(Base):
    __tablename__ = "clean_duplicates"
    __table_args__ = (
        UniqueConstraint("clean_job_id", "raw_data_id", name="uq_clean_duplicate_job_raw"),
        Index("idx_clean_duplicates_job_id", "clean_job_id", "id"),
    )

    id = Column(Integer, primary_key=True)
    clean_job_id = Column(Integer, ForeignKey("clean_jobs.id", ondelete="CASCADE"), nullable=False)
    raw_data_id = Column(Integer, ForeignKey("raw_data.id"), nullable=False, index=True)
    kept_raw_data_id = Column(Integer, ForeignKey("raw_data.id"), nullable=True, index=True)
    dedup_basis = Column(String(40), nullable=False)
    dedup_key = Column(JSON, nullable=False)
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)


class CleanedDataRecord(Base):
    __tablename__ = "cleaned_data"

    id = Column(Integer, primary_key=True, index=True)
    raw_data_id = Column(Integer, ForeignKey("raw_data.id"))
    clean_job_id = Column(Integer, ForeignKey("clean_jobs.id"), nullable=False)
    country_code = Column(String(8), nullable=True, index=True, comment='ISO 国家码，如 US/DE/JP')
    platform = Column(String(50))
    month = Column(Integer)
    week = Column(String(50))
    week_of_month = Column(Integer, nullable=False, default=0, server_default="0")
    category_lv1 = Column(String(100))
    category_lv2 = Column(String(100))
    category_lv3 = Column(String(100))
    category_lv4 = Column(String(100))
    category_lv5 = Column(String(100))
    item_id = Column(String(100))
    item_url = Column(Text)
    item_name = Column(Text)
    item_image = Column(Text)
    ref_price = Column(Numeric(12, 2))
    brand_raw = Column(String(200))
    shop_name = Column(String(200))
    sales_qty = Column(Integer)
    sales_amount = Column(Numeric(14, 2))
    price = Column(Numeric(12, 2))
    brand_std = Column(String(100))
    model_std              = Column(String(100))
    category_lv0           = Column(String(100))
    calc_price             = Column(Numeric(12, 2))
    corrected_sales_qty    = Column(Integer)
    corrected_sales_amount = Column(Numeric(14, 2))
    created_at             = Column(DateTime, default=datetime.utcnow)
    is_recovered           = Column(SmallInteger, default=0)

    job = relationship("CleanJobRecord", back_populates="cleaned_data")


# ─────────────────────────── Pydantic Schemas ───────────────────────────

class CountryOut(BaseModel):
    id: int
    code: str
    name_cn: str
    name_en: Optional[str] = None
    currency_code: str
    currency_symbol: Optional[str] = None
    region: str
    is_active: int
    sort_order: int

    model_config = {"from_attributes": True}


class CountryOptionOut(BaseModel):
    code: str
    name_cn: str
    name_en: Optional[str] = None
    currency_code: str
    currency_symbol: Optional[str] = None
    region: str


class CountryIn(BaseModel):
    code: str
    name_cn: str
    name_en: Optional[str] = None
    currency_code: str
    currency_symbol: Optional[str] = None
    region: str = "overseas"
    is_active: int = 1
    sort_order: int = 100

    @field_validator("code", "name_cn", "currency_code")
    @classmethod
    def validate_required_text(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("不能为空")
        return value

    @field_validator("region")
    @classmethod
    def validate_region(cls, value: str) -> str:
        value = value.strip().lower()
        if value not in {"domestic", "overseas"}:
            raise ValueError("region 只能为 domestic 或 overseas")
        return value


class CountryUpdate(BaseModel):
    name_cn: Optional[str] = None
    name_en: Optional[str] = None
    currency_code: Optional[str] = None
    currency_symbol: Optional[str] = None
    region: Optional[str] = None
    is_active: Optional[int] = None
    sort_order: Optional[int] = None

    @field_validator("region")
    @classmethod
    def validate_region(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return value
        value = value.strip().lower()
        if value not in {"domestic", "overseas"}:
            raise ValueError("region 只能为 domestic 或 overseas")
        return value


class ExchangeRateOut(BaseModel):
    id: int
    country_code: str
    country_name: Optional[str] = None
    currency_code: str
    currency_symbol: Optional[str] = None
    rate_to_cny: float
    source: str
    operator: Optional[str] = None
    remark: Optional[str] = None
    updated_at: Optional[str] = None


class ExchangeRateIn(BaseModel):
    country_code: str
    rate_to_cny: float
    remark: Optional[str] = None

    @field_validator("country_code")
    @classmethod
    def validate_country_code(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("不能为空")
        return value

    @field_validator("rate_to_cny")
    @classmethod
    def validate_rate(cls, value: float) -> float:
        if value <= 0:
            raise ValueError("汇率必须大于 0")
        return value


class ExchangeRateUpdate(BaseModel):
    rate_to_cny: Optional[float] = None
    remark: Optional[str] = None


class ExchangeRateOptionOut(BaseModel):
    platform: Optional[str] = None
    rate_month: Optional[int] = None
    rate_to_usd: Optional[float] = None
    country_code: str
    country_name: str
    currency_code: str
    currency_symbol: Optional[str] = None
    rate_to_cny: float


class UploadFileOut(BaseModel):
    id: int
    filename: str
    platform: Optional[str]
    month_range: Optional[str]
    period_type: str = "month"
    weeks: Optional[list[int]] = None
    row_count: int
    status: str
    template_id: Optional[int] = None
    batch_key:    Optional[str] = None
    data_region:  Optional[str] = None
    country_code: Optional[str] = None
    data_year:    Optional[int] = None
    data_month:   Optional[int] = None
    uploaded_at: str

    model_config = {"from_attributes": True}


class UploadDownloadJobOut(BaseModel):
    job_id: int
    file_id: int
    status: str
    progress: int
    filename: Optional[str] = None
    download_url: Optional[str] = None
    error_msg: Optional[str] = None
    created_at: Optional[str] = None
    finished_at: Optional[str] = None

    model_config = {"from_attributes": True}


class RawDataOut(BaseModel):
    price_raw: Optional[str] = None
    id: int
    file_id: int
    country_code: Optional[str] = None
    source_category_code: Optional[str] = None
    source_category_name: Optional[str] = None
    platform: Optional[str]
    month: Optional[int]
    week: Optional[str] = None
    week_of_month: int = 0
    category_lv0: Optional[str]
    category_lv1: Optional[str]
    category_lv2: Optional[str]
    item_id: Optional[str]
    item_name: Optional[str]
    item_image: Optional[str]
    item_url: Optional[str]
    ref_price: Optional[float]
    brand_raw: Optional[str]
    shop_name: Optional[str]
    sales_qty: Optional[int]
    sales_amount: Optional[float]
    price: Optional[float]
    brand_std: Optional[str]
    model_std: Optional[str]
    extra_data: Optional[dict] = None

    model_config = {"from_attributes": True}


class CleanJobOut(BaseModel):
    id: int
    file_ids: list
    rules: dict
    status: str
    row_in: int
    row_out: int
    row_filtered: int = 0
    row_duplicated: Optional[int] = None
    dispatch_batch_id: Optional[int] = None
    dispatch_category_code: Optional[str] = None
    task_name: Optional[str] = None
    category_code: Optional[str] = None
    platform: Optional[str] = None
    month: Optional[int] = None
    week_of_month: int = 0
    source_scope: Optional[dict] = None
    progress: int = 0
    progress_stage: Optional[str] = None
    error_msg: Optional[str] = None
    created_at: datetime
    updated_at: Optional[datetime] = None

    @field_serializer("created_at", "updated_at")
    def serialize_created_at(self, value: datetime | None):
        return format_beijing_datetime(value)

    model_config = {"from_attributes": True}


class CleanPoolCategoryOut(BaseModel):
    category_code: str
    category_name: Optional[str] = None
    platform: Optional[str] = None
    current_batch_count: int = 0
    pending_count: int = 0
    active_job_count: int = 0


class CleanMonthlyPoolOut(BaseModel):
    week_of_month: int = 0
    category_code: str
    category_name: Optional[str] = None
    platform: Optional[str] = None
    month: int
    dispatched_count: int = 0
    pending_count: int = 0
    queued_count: int = 0
    existing_job_id: Optional[int] = None
    existing_job_name: Optional[str] = None
    existing_job_status: Optional[str] = None
    has_reviewed_or_published: bool = False


class UpsertMonthlyCleanTaskIn(BaseModel):
    week: Optional[int] = None

    @field_validator("week", mode="before")
    @classmethod
    def validate_week(cls, value):
        return normalize_week(value, required=True) if value is not None else None

    category_code: str
    platform: str
    month: int
    rules: Optional[dict] = None
    force_reclean: bool = False
    force_rebuild: bool = False

    @field_validator("category_code", "platform")
    @classmethod
    def validate_non_blank_string(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("不能为空")
        return stripped

    @field_validator("month")
    @classmethod
    def validate_month(cls, value: int) -> int:
        if value < 100000 or value > 999999:
            raise ValueError("月份必须为 YYYYMM 格式")
        month_part = value % 100
        if month_part < 1 or month_part > 12:
            raise ValueError("月份必须为 YYYYMM 格式")
        return value


class UpsertMonthlyCleanTaskOut(BaseModel):
    job: CleanJobOut
    snapshot_count: int
    action: str
    match_status: str


class CreateCleanTaskIn(BaseModel):
    category_code: str
    platform: Optional[str] = None
    dispatch_batch_id: Optional[int] = None
    task_name: Optional[str] = None
    rules: dict = Field(default_factory=lambda: {"dedup": True})


class CreateCleanTaskOut(BaseModel):
    job: CleanJobOut
    snapshot_count: int
    match_status: str


class CurrencyAmountsOut(BaseModel):
    exchange_rate: Optional[float] = None
    exchange_rate_usd: Optional[float] = None
    exchange_rate_month: Optional[int] = None
    exchange_rate_source: Optional[str] = None
    price_usd: Optional[float] = None
    ref_price_usd: Optional[float] = None
    sales_amount_usd: Optional[float] = None
    adjusted_price_usd: Optional[float] = None


class CleanedDataOut(CurrencyAmountsOut):
    id: int
    clean_job_id: int
    country_code: Optional[str] = None
    currency_code: Optional[str] = None
    exchange_rate: Optional[float] = None
    platform: Optional[str]
    month: Optional[int]
    category_lv1: Optional[str]
    category_lv2: Optional[str]
    item_id: Optional[str]
    item_name: Optional[str]
    item_url: Optional[str]
    ref_price: Optional[float]
    ref_price_cny: Optional[float] = None
    brand_raw: Optional[str]
    shop_name: Optional[str]
    sales_qty: Optional[int]
    sales_amount: Optional[float]
    sales_amount_cny: Optional[float] = None
    price: Optional[float]
    price_cny: Optional[float] = None
    brand_std: Optional[str]
    model_std: Optional[str]

    model_config = {"from_attributes": True}


class InterventionRuleIn(BaseModel):
    name: str
    category_code: str
    action: str = "filter"
    priority: int = 100
    conditions: dict


class InterventionRulePatch(BaseModel):
    name: Optional[str] = None
    category_code: Optional[str] = None
    action: Optional[str] = None
    priority: Optional[int] = None
    conditions: Optional[dict] = None
    is_active: Optional[int] = None


class InterventionRuleOut(BaseModel):
    id: int
    name: str
    category_code: str
    action: str
    priority: int
    conditions: dict
    is_active: int
    created_at: datetime
    updated_at: Optional[datetime] = None

    @field_serializer("created_at", "updated_at")
    def serialize_datetime(self, value: datetime | None):
        return format_beijing_datetime(value)

    model_config = {"from_attributes": True}


class PaginatedResponse(BaseModel):
    total: int
    page: int
    page_size: int
    items: list


# ─────────────────────────── 品类 ───────────────────────────

class Category(Base):
    __tablename__ = "categories"

    id          = Column(Integer, primary_key=True, index=True)
    code        = Column(String(50),  nullable=False, unique=True)
    name        = Column(String(100), nullable=False)
    parent_code = Column(String(50),  nullable=True,  comment='父品类码，NULL 表示顶级品类')
    sort_order  = Column(Integer,     nullable=False,  default=0, server_default='0', comment='排序值')
    created_at  = Column(DateTime, default=datetime.utcnow)


class CategoryOut(BaseModel):
    id:          int
    code:        str
    name:        str
    parent_code: Optional[str] = None
    sort_order:  int = 0
    created_at:  datetime

    @field_serializer("created_at")
    def serialize_created_at(self, value: datetime | None):
        return format_beijing_datetime(value)

    model_config = {"from_attributes": True}


class CategoryCreate(BaseModel):
    code:        str
    name:        str
    parent_code: Optional[str] = None
    sort_order:  int = 0


# ─────────────────────────── 元数据规格 ───────────────────────────

class MetadataSpec(Base):
    __tablename__ = "metadata_specs"
    __table_args__ = (
        UniqueConstraint("category_code", "spec_name", name="uq_category_spec"),
    )

    id             = Column(Integer, primary_key=True, index=True)
    category_code  = Column(String(100), nullable=False)
    spec_name      = Column(String(200), nullable=False)
    spec_type      = Column(String(50),  nullable=False)
    spec_values    = Column(Text)                         # 逗号分隔
    required       = Column(Integer, default=0)           # 0/1
    decimal_places = Column(Integer, default=None)
    single_select  = Column(Integer, default=1)           # 0/1
    sort_order     = Column(Integer, nullable=False, default=0, server_default="0")
    created_at     = Column(DateTime, default=datetime.utcnow)
    updated_at     = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class MetadataSpecIn(BaseModel):
    category_code:  str
    spec_name:      str
    spec_type:      str
    spec_values:    Optional[str] = None
    required:       bool = False
    decimal_places: Optional[int] = None
    single_select:  bool = True
    sort_order:     int = Field(default=0, ge=0, le=2147483647, strict=True)


class MetadataSpecOut(BaseModel):
    id:             int
    category_code:  str
    spec_name:      str
    spec_type:      str
    spec_values:    Optional[str]
    required:       bool
    decimal_places: Optional[int]
    single_select:  bool
    sort_order:     int
    created_at:     datetime
    updated_at:     datetime

    @field_serializer("created_at", "updated_at")
    def serialize_datetime(self, value: datetime | None):
        return format_beijing_datetime(value)

    model_config = {"from_attributes": True}


# ─────────────────────────── 品类扩展字段配置 ───────────────────────────

class CategoryExtraField(Base):
    """品类扩展字段配置：定义哪些品类额外展示/维护哪些字段（如智能平板/学习平板的产品系列）。"""
    __tablename__ = "category_extra_fields"
    __table_args__ = (
        UniqueConstraint("category_code", "field_key", name="uq_category_extra_field"),
    )

    id            = Column(Integer, primary_key=True, index=True)
    category_code = Column(String(50), nullable=False, comment='品类码')
    field_key     = Column(String(100), nullable=False, comment='字段键，对应 models 列（如 series）')
    field_label   = Column(String(200), nullable=False, comment='字段展示名（如 产品系列）')
    field_type    = Column(String(50), nullable=False, default='text', comment='字段类型（text/select 等）')
    required      = Column(Integer, nullable=False, default=0, comment='是否必填 0/1')
    sort_order    = Column(Integer, nullable=False, default=0, comment='排序值，越小越靠前')
    created_at    = Column(DateTime, default=datetime.utcnow)
    updated_at    = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class CategoryExtraFieldOut(BaseModel):
    id:            int
    category_code: str
    field_key:     str
    field_label:   str
    field_type:    str
    required:      bool
    sort_order:    int
    created_at:    datetime
    updated_at:    datetime

    @field_serializer("created_at", "updated_at")
    def serialize_datetime(self, value: datetime | None):
        return format_beijing_datetime(value)

    model_config = {"from_attributes": True}


# ─────────────────────────── 品类清洗扩展字段 ───────────────────────────

class CategoryCustomField(Base):
    """品类清洗扩展字段配置（条目级）。

    用于给某个品类的每条清洗结果增加自定义列（如智能投影的「智能」），
    取值保存在 ``match_result_extra_values``，不写入型号属性。
    """
    __tablename__ = "category_custom_fields"
    __table_args__ = (
        UniqueConstraint("category_code", "field_key", name="uq_category_custom_field"),
    )

    id            = Column(Integer, primary_key=True, index=True)
    category_code = Column(String(50), nullable=False, index=True, comment='品类码')
    field_key     = Column(String(100), nullable=False, comment='字段键（英文，如 is_smart）')
    field_label   = Column(String(200), nullable=False, comment='字段展示名（如 智能）')
    field_type    = Column(String(20), nullable=False, default='enum', comment='enum/text/bool/number')
    options       = Column(Text, nullable=True, comment='枚举可选值，逗号分隔（如 是,否）')
    default_value = Column(String(200), nullable=True, comment='未命中自动规则时的默认值')
    auto_keywords = Column(Text, nullable=True, comment='自动判定关键词，逗号/换行分隔')
    auto_value    = Column(String(200), nullable=True, comment='命中自动关键词时的取值')
    required      = Column(Integer, nullable=False, default=0, comment='是否必填 0/1')
    export        = Column(Integer, nullable=False, default=1, comment='是否参与导出 0/1')
    sort_order    = Column(Integer, nullable=False, default=0, comment='排序值，越小越靠前')
    is_active     = Column(Integer, nullable=False, default=1, comment='是否启用 0/1')
    created_at    = Column(DateTime, default=datetime.utcnow)
    updated_at    = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class CategoryCustomFieldOut(BaseModel):
    id:            int
    category_code: str
    field_key:     str
    field_label:   str
    field_type:    str
    options:       Optional[str] = None
    default_value: Optional[str] = None
    auto_keywords: Optional[str] = None
    auto_value:    Optional[str] = None
    required:      bool = False
    export:        bool = True
    sort_order:    int = 0
    is_active:     bool = True
    created_at:    datetime
    updated_at:    datetime

    @field_serializer("created_at", "updated_at")
    def serialize_datetime(self, value: datetime | None):
        return format_beijing_datetime(value)

    model_config = {"from_attributes": True}


class CategoryCustomFieldIn(BaseModel):
    category_code: str
    field_key:     str
    field_label:   str
    field_type:    str = "enum"
    options:       Optional[str] = None
    default_value: Optional[str] = None
    auto_keywords: Optional[str] = None
    auto_value:    Optional[str] = None
    required:      bool = False
    export:        bool = True
    sort_order:    int = 0
    is_active:     bool = True

    @field_validator("field_key")
    @classmethod
    def validate_field_key(cls, value: str) -> str:
        import re
        text = (value or "").strip()
        if not re.fullmatch(r"[a-z][a-z0-9_]*", text):
            raise ValueError("字段键只能包含小写字母、数字、下划线，且以字母开头")
        return text

    @field_validator("field_type")
    @classmethod
    def validate_field_type(cls, value: str) -> str:
        text = (value or "").strip()
        if text not in {"enum", "text", "bool", "number"}:
            raise ValueError("字段类型仅支持 enum/text/bool/number")
        return text

    @field_validator("field_label")
    @classmethod
    def validate_field_label(cls, value: str) -> str:
        text = (value or "").strip()
        if not text:
            raise ValueError("字段展示名不能为空")
        return text


class CategoryCustomFieldPatch(BaseModel):
    field_label:   Optional[str] = None
    field_type:    Optional[str] = None
    options:       Optional[str] = None
    default_value: Optional[str] = None
    auto_keywords: Optional[str] = None
    auto_value:    Optional[str] = None
    required:      Optional[bool] = None
    export:        Optional[bool] = None
    sort_order:    Optional[int] = None
    is_active:     Optional[bool] = None


# ─────────────────────────── 型号主信息 ───────────────────────────

class BrandRecord(Base):
    __tablename__ = "brands"

    id          = Column(Integer, primary_key=True, index=True)
    brand_code  = Column(String(100), nullable=False, unique=True, index=True)
    brand_name  = Column(String(200), nullable=True)
    # 首次创建品牌时录入的原始上传名，仅在品牌首次落库时写入；后续无论 brand_name 如何修改都保持不变。
    original_brand_name = Column(String(200), nullable=True)
    brand_alias_name = Column(String(200), nullable=True)
    status      = Column(String(20), nullable=False, default="active")
    created_at  = Column(DateTime, default=datetime.utcnow)
    updated_at  = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class BrandCategory(Base):
    """品牌直接指派的品类（一个品牌可对应多个品类）"""
    __tablename__ = "brand_categories"
    __table_args__ = (
        UniqueConstraint("brand_code", "category_code", name="uq_brand_category"),
    )

    id            = Column(Integer, primary_key=True, autoincrement=True)
    brand_code    = Column(String(100), nullable=False, index=True)
    category_code = Column(String(50), nullable=False, index=True)
    created_at    = Column(DateTime, default=datetime.utcnow)


class ModelRecord(Base):
    __tablename__ = "models"
    __table_args__ = (
        UniqueConstraint("brand_code", "category_code", "series", "model_code", name="uq_model"),
    )

    id            = Column(Integer, primary_key=True, index=True)
    brand_code    = Column(String(100), nullable=False)
    model_code    = Column(String(100), nullable=True)
    category_code = Column(String(50), ForeignKey("categories.code", ondelete="SET NULL"), nullable=True)
    brand_name    = Column(String(200))
    model_name    = Column(String(200))
    launch_year   = Column(Integer)
    launch_month  = Column(Integer)
    launch_week   = Column(Integer)
    launch_price  = Column(Numeric(12, 2))
    url           = Column(Text)
    series        = Column(String(200), nullable=True, comment='产品系列（品类扩展字段）')
    status    = Column(String(20), nullable=False, default='active')
    operator  = Column(String(100), nullable=True)
    created_at    = Column(DateTime, default=datetime.utcnow)
    updated_at    = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    specs   = relationship("ModelSpec",  back_populates="model", cascade="all, delete-orphan")
    aliases = relationship("ModelAlias", back_populates="model", cascade="all, delete-orphan")
    category = relationship("Category", foreign_keys=[category_code], primaryjoin="ModelRecord.category_code == Category.code", viewonly=True)


class ModelSpec(Base):
    __tablename__ = "model_specs"

    id         = Column(Integer, primary_key=True, index=True)
    model_id   = Column(Integer, ForeignKey("models.id"), nullable=False)
    spec_name  = Column(String(200), nullable=False)
    spec_value = Column(Text)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    model = relationship("ModelRecord", back_populates="specs")


class ModelAlias(Base):
    __tablename__ = "model_aliases"

    id         = Column(Integer, primary_key=True, index=True)
    model_id   = Column(Integer, ForeignKey("models.id", ondelete="CASCADE"), nullable=False)
    alias_code = Column(String(200), nullable=False, unique=True)
    created_at = Column(DateTime, default=datetime.utcnow)

    model = relationship("ModelRecord", back_populates="aliases")


class ModelSpecIn(BaseModel):
    spec_name:  str
    spec_value: Optional[str] = None


class ModelSpecOut(BaseModel):
    id:         int
    spec_name:  str
    spec_value: Optional[str]

    model_config = {"from_attributes": True}


class ModelAliasOut(BaseModel):
    id:         int
    alias_code: str

    model_config = {"from_attributes": True}


class BrandIn(BaseModel):
    brand_code: str
    brand_name: Optional[str] = None
    alias_name: Optional[str] = None


class BrandOut(BaseModel):
    brand_code: str
    brand_name: Optional[str] = None
    original_brand_name: Optional[str] = None
    category_codes: list[str] = []
    model_count: int = 0
    alias_count: int = 0
    brand_alias_name: Optional[str] = None

    model_config = {"from_attributes": True}


class ItemUrlMapping(Base):
    __tablename__ = "item_url_mappings"
    __table_args__ = (UniqueConstraint("platform", "item_id", "data_period", name="uq_platform_item_period"),)

    id         = Column(Integer, primary_key=True, autoincrement=True)
    platform   = Column(String(20), nullable=False)
    item_id    = Column(String(100), nullable=False)
    item_url   = Column(Text, nullable=True)
    brand_code = Column(String(100), nullable=True)          # 品牌已知但型号未知时填充
    model_id   = Column(Integer, ForeignKey("models.id"), nullable=True)
    category_code = Column(String(50), nullable=True, index=True)  # 导入/创建时记录所属品类；型号匹配后也可用型号品类兜底
    price      = Column(Numeric(10, 2), nullable=True)
    source     = Column(String(30),   nullable=True,  comment='model_db_import/manual/match_confirm/url_import')
    is_enabled = Column(SmallInteger, nullable=False, default=1, server_default="1", comment='是否参与映射库自动匹配')
    enablement_auto = Column(SmallInteger, nullable=False, default=1, server_default="1", comment="按处理月份自动启用上月链接")
    data_period = Column(Integer, Computed("coalesce(data_year, 0) * 100 + coalesce(data_month, 0)", persisted=False))
    data_year  = Column(SmallInteger, nullable=True,  comment='关联的上传年份')
    data_month = Column(SmallInteger, nullable=True,  comment='关联的上传月份')
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)
    updated_at = Column(DateTime, nullable=False, default=datetime.utcnow,
                        onupdate=datetime.utcnow)

    model = relationship("ModelRecord")


class ItemExclusion(Base):
    """人工排除沉淀库：记录被人工排除的商品，供后续清洗任务按同品类自动沿用排除。

    复用匹配键：优先 (platform, item_id)，无链接时回退规范化标题 item_name_norm；
    category_code 限定复用范围（同品类内生效）。
    """
    __tablename__ = "item_exclusions"
    __table_args__ = (
        Index("idx_item_excl_cat_item", "category_code", "platform", "item_id"),
        Index("idx_item_excl_cat_name", "category_code", "item_name_norm"),
    )

    id             = Column(Integer, primary_key=True, autoincrement=True)
    category_code  = Column(String(50), nullable=True, index=True, comment='限定复用的品类码')
    platform       = Column(String(20), nullable=True)
    item_id        = Column(String(100), nullable=True)
    item_url       = Column(String(500), nullable=True)
    item_name      = Column(Text, nullable=True)
    item_name_norm = Column(String(500), nullable=True, comment='规范化标题，标题兜底匹配键')
    reason         = Column(String(500), nullable=True)
    source         = Column(String(30), nullable=True, comment='manual/same_title')
    created_at     = Column(DateTime, nullable=False, default=datetime.utcnow)
    updated_at     = Column(DateTime, nullable=False, default=datetime.utcnow,
                            onupdate=datetime.utcnow)


class HistoricalMapping(Base):
    __tablename__ = "historical_mappings"
    __table_args__ = (
        Index("idx_hist_item_period", "platform", "item_id", "year", "month_num", "week"),
        Index("idx_hist_url_period", "platform", "item_url", "year", "month_num", "week", mysql_length={"item_url": 255}),
        Index("idx_hist_name_period", "platform", "item_name_norm", "year", "month_num", "week", mysql_length={"item_name_norm": 255}),
        Index("idx_hist_batch", "import_batch"),
        Index("idx_hist_month", "month"),
    )

    id = Column(Integer, primary_key=True, index=True)
    import_batch = Column(String(200), nullable=True)

    platform = Column(String(50), nullable=False)
    item_id = Column(String(200), nullable=True)
    item_url = Column(Text, nullable=True)
    item_name = Column(Text, nullable=False)
    item_name_norm = Column(Text, nullable=False)

    year = Column(Integer, nullable=False)
    month_num = Column(Integer, nullable=False)
    week = Column(String(50), nullable=True)
    month = Column(String(7), nullable=False)
    report_type = Column(String(100), nullable=True)
    channel = Column(String(100), nullable=True)

    category_name_raw = Column(String(200), nullable=True)
    category_code_raw = Column(String(100), nullable=True)
    brand_raw = Column(String(200), nullable=True)
    brand_code_raw = Column(String(100), nullable=True)

    model_text = Column(String(200), nullable=True)
    model_type = Column(String(200), nullable=True)
    model_code_raw = Column(String(100), nullable=True)
    model_id = Column(Integer, ForeignKey("models.id"), nullable=True)
    model_code = Column(String(100), nullable=True)
    category_code = Column(String(50), nullable=True)

    sales_amount = Column(Numeric(14, 2), nullable=True)
    sales_qty = Column(Integer, nullable=True)
    price = Column(Numeric(14, 2), nullable=True)

    match_key_type = Column(String(50), nullable=False)
    raw_payload = Column(JSON, nullable=False)

    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)
    updated_at = Column(DateTime, nullable=False, default=datetime.utcnow, onupdate=datetime.utcnow)

    model = relationship("ModelRecord")


class ItemUrlMappingIn(BaseModel):

    platform:   str
    item_id:    str
    item_url:   Optional[str] = None
    brand_code: Optional[str] = None   # 品牌已知但型号未知时填充
    model_id:   Optional[int] = None
    price:      Optional[float] = None
    category_code: Optional[str] = None
    data_year: Optional[int] = Field(None, ge=1, le=9999)
    data_month: Optional[int] = Field(None, ge=1, le=12)


class ItemUrlMappingOut(BaseModel):
    id:            int
    platform:      str
    item_id:       str
    item_url:      Optional[str] = None
    model_id:      Optional[int] = None
    price:         Optional[float]
    brand_code:    Optional[str] = None
    model_code:    Optional[str] = None
    brand_name:    Optional[str] = None
    model_name:    Optional[str] = None
    series:        Optional[str] = None
    category_code: Optional[str] = None
    category_name: Optional[str] = None
    item_name:     Optional[str] = None
    source:        Optional[str] = None
    is_enabled:    bool = True
    enablement_auto: bool = True
    data_year:     Optional[int] = None
    data_month:    Optional[int] = None
    operator:      Optional[str] = None
    created_at:    datetime
    updated_at:    Optional[datetime] = None

    @field_serializer("created_at", "updated_at")
    def serialize_datetime(self, value: datetime | None):
        return format_beijing_datetime(value)

    model_config = {"from_attributes": True}


# ─────────────────────────── 规则引擎 ───────────────────────────

class NoiseWord(Base):
    __tablename__ = "noise_words"
    __table_args__ = (
        UniqueConstraint("keyword", "match_field", name="uq_noise_keyword_field"),
    )

    id            = Column(Integer, primary_key=True, index=True)
    keyword       = Column(String(200), nullable=False)
    match_field   = Column(String(20),  default="item_name")  # item_name/shop_name/brand_raw
    is_active     = Column(SmallInteger, default=1)
    created_by    = Column(String(50))
    created_at    = Column(DateTime, default=datetime.utcnow)
    category_code = Column(String(50), nullable=True, index=True)


class InterventionRule(Base):
    __tablename__ = "intervention_rules"
    __table_args__ = (
        CheckConstraint("action IN ('filter', 'allow')", name="ck_intervention_rule_action"),
    )

    id            = Column(Integer, primary_key=True, index=True)
    name          = Column(String(100), nullable=False)
    category_code = Column(String(50), nullable=False, index=True)
    action        = Column(String(20), nullable=False, default="filter")
    priority      = Column(Integer, default=100)
    conditions    = Column(JSON, nullable=False)
    is_active     = Column(SmallInteger, default=1)
    created_by    = Column(String(50))
    created_at    = Column(DateTime, default=datetime.utcnow)
    updated_at    = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class FilteredItem(Base):
    __tablename__ = "filtered_items"

    id                     = Column(Integer, primary_key=True, index=True)
    raw_data_id            = Column(Integer, ForeignKey("raw_data.id"))
    clean_job_id           = Column(Integer, ForeignKey("clean_jobs.id"))
    matched_keyword        = Column(String(200))
    intervention_rule_id   = Column(Integer, ForeignKey("intervention_rules.id", ondelete="SET NULL"), nullable=True)
    intervention_rule_name = Column(String(100), nullable=True)
    matched_reason         = Column(Text, nullable=True)
    is_recovered           = Column(SmallInteger, default=0)
    recovered_at           = Column(DateTime)
    created_at             = Column(DateTime, default=datetime.utcnow)


class InterferenceLink(Base):
    __tablename__ = "interference_links"

    id            = Column(Integer, primary_key=True, index=True)
    url           = Column(String(500), nullable=False, unique=True, index=True)
    category_code = Column(String(50), nullable=False, index=True)
    remark        = Column(String(200), nullable=True)
    created_by    = Column(String(50))
    created_at    = Column(DateTime, default=datetime.utcnow)


class BrandAlias(Base):
    __tablename__ = "brand_aliases"

    id          = Column(Integer, primary_key=True, index=True)
    alias_name  = Column(String(200), nullable=False)
    brand_code  = Column(String(100), nullable=False)
    is_active   = Column(SmallInteger, default=1)
    created_by  = Column(String(50))
    created_at  = Column(DateTime, default=datetime.utcnow)


class MatchRule(Base):
    __tablename__ = "match_rules"
    __table_args__ = (
        CheckConstraint("match_type IN ('contains', 'exact')", name="ck_match_rule_type"),
    )

    id          = Column(Integer, primary_key=True, index=True)
    keyword     = Column(String(200), nullable=False, unique=True)
    match_type  = Column(String(20),  default="contains")  # contains/exact
    model_id    = Column(Integer, ForeignKey("models.id"), nullable=False)
    priority    = Column(Integer, default=100)
    is_active   = Column(SmallInteger, default=1)
    created_by  = Column(String(50))
    created_at  = Column(DateTime, default=datetime.utcnow)


class AttrRule(Base):
    __tablename__ = "attr_rules"
    __table_args__ = (
        UniqueConstraint("keyword", "attr_name", "category_code", name="uq_attr_rule"),
        CheckConstraint("match_type IN ('contains', 'exact')", name="ck_attr_rule_type"),
    )

    id            = Column(Integer, primary_key=True, index=True)
    keyword       = Column(String(200), nullable=False)
    match_type    = Column(String(20),  default="contains")   # contains / exact
    attr_name     = Column(String(100), nullable=False)
    attr_value    = Column(String(200), nullable=False)
    category_code = Column(String(100), nullable=True)        # NULL = 全局生效
    priority      = Column(Integer,     default=100)
    is_active     = Column(SmallInteger, default=1)
    created_by    = Column(String(50))
    created_at    = Column(DateTime, default=datetime.utcnow)


# ─────────────────────────── 白牌/公模归类 ───────────────────────────

class WhiteLabelPolicy(Base):
    """品类级白牌归类策略：控制是否自动归类以及归类模式。"""
    __tablename__ = "white_label_policies"
    __table_args__ = (
        UniqueConstraint("category_code", name="uq_white_label_policy_category"),
    )

    id                 = Column(Integer, primary_key=True, index=True)
    category_code      = Column(String(50), ForeignKey("categories.code", ondelete="CASCADE"), nullable=False)
    enabled            = Column(SmallInteger, nullable=False, default=0, server_default="0")
    mode               = Column(String(20), nullable=False, default="off", server_default="off")  # off/suggest/auto
    brand_code         = Column(String(100), nullable=False, default="无品牌", server_default="无品牌")
    unmatched_model_id = Column(Integer, ForeignKey("models.id", ondelete="SET NULL"), nullable=True)
    created_at         = Column(DateTime, default=datetime.utcnow)
    updated_at         = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class WhiteLabelRule(Base):
    """白牌/公模归类关键词规则：标题关键词 → 占位型号（类型）。"""
    __tablename__ = "white_label_rules"
    __table_args__ = (
        UniqueConstraint("category_code", "keyword", "model_id", name="uq_white_label_rule"),
        CheckConstraint("match_type IN ('contains', 'exact')", name="ck_white_label_rule_type"),
        Index("idx_white_label_rule_category", "category_code", "is_active", "priority"),
    )

    id            = Column(Integer, primary_key=True, index=True)
    category_code = Column(String(50), ForeignKey("categories.code", ondelete="CASCADE"), nullable=False)
    keyword       = Column(String(200), nullable=False)
    match_type    = Column(String(20), nullable=False, default="contains", server_default="contains")
    model_id      = Column(Integer, ForeignKey("models.id", ondelete="CASCADE"), nullable=False)
    priority      = Column(Integer, nullable=False, default=100, server_default="100")
    is_active     = Column(SmallInteger, nullable=False, default=1, server_default="1")
    created_at    = Column(DateTime, default=datetime.utcnow)
    updated_at    = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


# ─────────────────────────── 型号匹配结果 ───────────────────────────

class AttributeCheck(Base):
    __tablename__ = "attribute_checks"
    __table_args__ = (UniqueConstraint("category_code", "name", name="uq_attribute_check_name"),)

    id = Column(Integer, primary_key=True)
    category_code = Column(String(100), nullable=False, index=True)
    name = Column(String(100), nullable=False)
    condition_field = Column(String(200), nullable=False)
    condition_value = Column(String(500), nullable=False)
    requirements = Column(JSON, nullable=False)
    enabled = Column(Boolean, nullable=False, default=True)
    version = Column(Integer, nullable=False, default=1)


class MatchResult(Base):
    __tablename__ = "match_results"
    __table_args__ = (
        Index("idx_match_results_job_status", "clean_job_id", "match_status"),
        Index("idx_match_results_job_raw", "clean_job_id", "raw_data_id"),
        Index("idx_match_reuse", "match_source", "match_status", "raw_data_id"),
    )

    id           = Column(Integer, primary_key=True, index=True)
    clean_job_id = Column(Integer, nullable=False)
    raw_data_id  = Column(Integer, nullable=False)
    model_id     = Column(Integer)
    # model_pending/attrs_pending are manual, non-publishable intermediate states.
    # matched/pending/confirmed/excluded/ignored.  ``ignored`` is scoped to the
    # current clean task and must never be copied to the item_exclusions reuse
    # store (unlike the manual ``excluded`` state).
    match_status = Column(String(20), default="pending")
    matched_by   = Column(String(20), default="auto")     # auto/manual
    match_source   = Column(String(20), nullable=True)      # s0/s0.2/s0.5/historical/s1/s2/s3/s4/manual
    is_disabled    = Column(SmallInteger, nullable=False, default=0)
    disable_reason = Column(String(100), nullable=True)
    brand_identified = Column(SmallInteger, default=1)
    price_flag = Column(String(20), nullable=True)
    price_ref = Column(Numeric(10, 2), nullable=True)
    adjusted_price = Column(Numeric(10, 2), nullable=True)
    sales_coefficient = Column(Numeric(14, 4), nullable=True)
    task_specs = Column(JSON(none_as_null=True))
    prev_task_specs = Column(JSON(none_as_null=True))
    dispute_reason = Column(String(500), nullable=True)
    review_note = Column(String(500), nullable=True)
    reviewed_at = Column(DateTime, nullable=True)
    # 人工操作前的状态快照，用于单条「撤销」回到上一次操作前
    prev_match_status = Column(String(20), nullable=True)
    prev_model_id = Column(Integer, nullable=True)
    prev_matched_by = Column(String(20), nullable=True)
    prev_match_source = Column(String(20), nullable=True)
    prev_dispute_reason = Column(String(500), nullable=True)
    prev_review_note = Column(String(500), nullable=True)
    prev_reviewed_at = Column(DateTime, nullable=True)
    created_at     = Column(DateTime, default=datetime.utcnow)
    updated_at   = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class ModelReviewBatch(Base):
    __tablename__ = "model_review_batches"

    id = Column(String(32), primary_key=True)
    clean_job_id = Column(Integer, nullable=False, index=True)
    operator = Column(String(100), nullable=False)
    snapshot = Column(JSON, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)


class MatchResultExtraValue(Base):
    """条目级品类扩展字段值（人工值持久化；自动值/默认值实时计算）。"""
    __tablename__ = "match_result_extra_values"
    __table_args__ = (
        UniqueConstraint("match_result_id", "field_key", name="uq_match_result_extra_field"),
        Index("idx_mrextra_field_value", "field_key", "field_value"),
    )

    id              = Column(Integer, primary_key=True, index=True)
    match_result_id = Column(Integer, ForeignKey("match_results.id", ondelete="CASCADE"), nullable=False, index=True)
    field_key       = Column(String(100), nullable=False)
    field_value     = Column(String(200), nullable=True)
    source          = Column(String(20), nullable=False, default="manual", comment='manual/auto')
    updated_at      = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class MatchResultCandidate(Base):
    __tablename__ = "match_result_candidates"

    id              = Column(Integer, primary_key=True, autoincrement=True)
    match_result_id = Column(Integer, ForeignKey("match_results.id"), nullable=False)
    model_id        = Column(Integer, nullable=False)
    match_source    = Column(String(20))
    score           = Column(Integer, nullable=False)
    rank            = Column(Integer, nullable=False)
    created_at      = Column(DateTime, default=datetime.utcnow)


class MatchTransferLog(Base):
    __tablename__ = "match_transfer_logs"
    __table_args__ = (
        Index("idx_mtl_from_job", "from_clean_job_id"),
        Index("idx_mtl_to_job", "to_clean_job_id"),
        Index("idx_mtl_match_result", "match_result_id"),
    )

    id                = Column(Integer, primary_key=True, autoincrement=True)
    match_result_id   = Column(Integer, nullable=False)
    raw_data_id       = Column(Integer, nullable=False)
    from_clean_job_id = Column(Integer, nullable=False)
    to_clean_job_id   = Column(Integer, nullable=False)
    operator          = Column(String(100), nullable=True)
    transferred_at    = Column(DateTime, default=datetime.utcnow, nullable=False)


class MatchResultAttr(Base):
    __tablename__ = "match_result_attrs"
    __table_args__ = (
        UniqueConstraint("match_result_id", "attr_name", name="uq_mr_attr_name"),
    )

    id               = Column(Integer, primary_key=True, index=True)
    match_result_id  = Column(Integer, ForeignKey("match_results.id"), nullable=False)
    attr_name        = Column(String(100), nullable=False)
    attr_value       = Column(String(200), nullable=False)
    rule_id          = Column(Integer, ForeignKey("attr_rules.id"), nullable=True)
    created_at       = Column(DateTime, default=datetime.utcnow)


class MatchCandidateOut(BaseModel):
    model_id:     int
    model_code:   Optional[str] = None
    model_name:   Optional[str] = None
    brand_code:   Optional[str] = None
    series:       Optional[str] = None
    match_source: Optional[str] = None
    score:        int
    rank:         int

    model_config = {"from_attributes": True}


class MatchResultOut(CurrencyAmountsOut):
    price_raw: Optional[str] = None
    id:           int
    clean_job_id: int
    raw_data_id:  int
    model_id:     Optional[int]
    match_status: str
    matched_by:   str
    match_source: Optional[str] = None
    is_disabled:    int = 0
    disable_reason: Optional[str] = None
    brand_identified: int = 1
    price_flag: Optional[str] = None
    price_ref: Optional[float] = None
    price: Optional[float] = None
    adjusted_price: Optional[float] = None
    sales_coefficient: Optional[float] = None
    dispute_reason: Optional[str] = None
    review_note: Optional[str] = None
    reviewed_at: Optional[datetime] = None
    revertible: bool = False
    # 关联字段（join 查询后填充）
    item_name:     Optional[str] = None
    item_id:       Optional[str] = None
    item_url:      Optional[str] = None
    brand_raw:     Optional[str] = None
    model_code:    Optional[str] = None
    brand_code:    Optional[str] = None
    series:        Optional[str] = None
    attr_count:    int = 0
    candidates:    list[MatchCandidateOut] = []
    sales_qty:     Optional[int] = None
    corrected_sales_qty: Optional[int] = None
    adjusted_sales_qty: Optional[int] = None
    category_name: Optional[str] = None
    country_code: Optional[str] = None
    country_name: Optional[str] = None
    currency_code: Optional[str] = None
    price_cny: Optional[float] = None
    ref_price_cny: Optional[float] = None
    sales_amount_cny: Optional[float] = None
    adjusted_price_cny: Optional[float] = None

    @field_serializer("reviewed_at")
    def serialize_reviewed_at(self, value: datetime | None):
        return format_beijing_datetime(value)

    model_config = {"from_attributes": True}


class MatchSummary(BaseModel):
    checks: int = 0
    clean_job_id: int
    total:       int
    url_matched: int = 0
    precise_matched: int = 0
    matched:     int
    text_only:   int = 0
    pending:     int
    confirmed:   int
    ai_confirmed: int = 0
    excluded:    int
    ignored:     int = 0
    disputed:    int = 0
    disabled:    int = 0
    unidentified_brand: int = 0
    missing_attrs: int = 0
    invalid_model: int = 0
    total_sales_qty: int = 0
    model_pending: int = 0
    attrs_pending: int = 0


# ─────────────────────────── 发布任务 ───────────────────────────

class PublishJob(Base):
    __tablename__ = "publish_jobs"

    id              = Column(Integer, primary_key=True, index=True)
    clean_job_id    = Column(Integer, nullable=False)
    status          = Column(String(20), default="done")
    published_count = Column(Integer, default=0)
    note            = Column(String(500))
    created_at      = Column(DateTime, default=datetime.utcnow)


class PublishJobOut(BaseModel):
    id:              int
    clean_job_id:    int
    status:          str
    published_count: int
    note:            Optional[str]
    created_at:      datetime

    @field_serializer("created_at")
    def serialize_created_at(self, value: datetime | None):
        return format_beijing_datetime(value)

    model_config = {"from_attributes": True}


class ModelIn(BaseModel):
    brand_code:    str
    model_code:    Optional[str] = None
    category_code: Optional[str] = None
    brand_name:    Optional[str] = None
    model_name:    Optional[str] = None
    launch_year:   Optional[int] = None
    launch_month:  Optional[int] = None
    launch_week:   Optional[int] = None
    launch_price:  Optional[float] = None
    url:           Optional[str] = None
    series:        Optional[str] = None
    status:        str = 'active'
    operator:      Optional[str] = None
    specs:         list[ModelSpecIn] = []


class ModelOut(BaseModel):
    id:            int
    brand_code:    str
    model_code:    Optional[str]
    category_code: Optional[str]
    category_name: Optional[str] = None   # JOIN 后填充，API 返回用
    attribute_workflow: bool = False
    attributes_complete: bool = True
    missing_required_specs: list[str] = Field(default_factory=list)
    brand_name:    Optional[str]
    model_name:    Optional[str]
    launch_year:   Optional[int]
    launch_month:  Optional[int]
    launch_week:   Optional[int]
    launch_price:  Optional[float]
    url:           Optional[str]
    series:        Optional[str]
    status:        str
    operator:      Optional[str]
    specs:         list[ModelSpecOut] = []
    aliases:       list[ModelAliasOut] = []
    created_at:    datetime
    updated_at:    datetime

    @field_serializer("created_at", "updated_at")
    def serialize_datetime(self, value: datetime | None):
        return format_beijing_datetime(value)

    model_config = {"from_attributes": True}


# ─────────────────────────── 导出任务 ───────────────────────────

class AttrRuleIn(BaseModel):
    keyword:       str
    match_type:    str = "contains"
    attr_name:     str
    attr_value:    str
    category_code: Optional[str] = None
    priority:      int = 100


class AttrRuleOut(BaseModel):
    id:            int
    keyword:       str
    match_type:    str
    attr_name:     str
    attr_value:    str
    category_code: Optional[str]
    priority:      int
    is_active:     int
    created_at:    datetime

    @field_serializer("created_at")
    def serialize_created_at(self, value: datetime | None):
        return format_beijing_datetime(value)

    model_config = {"from_attributes": True}


class MatchResultAttrOut(BaseModel):
    id:              int
    match_result_id: int
    attr_name:       str
    attr_value:      str
    rule_id:         Optional[int]

    model_config = {"from_attributes": True}


class ExportJob(Base):
    __tablename__ = "export_jobs"

    id               = Column(Integer, primary_key=True, index=True)
    clean_job_id     = Column(Integer, nullable=True)
    period_type      = Column(String(10), nullable=False, default="month", server_default="month")
    weeks            = Column(JSON, nullable=True)
    months           = Column(JSON, nullable=True)
    category_code    = Column(String(100), nullable=True)
    platforms        = Column(JSON, nullable=True)
    filename_prefix  = Column(String(255), nullable=False, default="已处理数据")
    status           = Column(String(20), default="pending")   # pending/running/done/error
    filename         = Column(String(500))
    token            = Column(String(64))
    rows             = Column(Integer)
    pending_rows     = Column(Integer)
    error_msg        = Column(Text)
    created_at       = Column(DateTime, default=datetime.utcnow)
    updated_at       = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class ExportDownload(Base):
    """One first successful file request per job and account."""
    __tablename__ = "export_downloads"
    __table_args__ = (UniqueConstraint("job_id", "user_id", name="uq_export_download_user"),)

    id = Column(Integer, primary_key=True)
    job_id = Column(Integer, ForeignKey("export_jobs.id", ondelete="CASCADE"), nullable=False)
    user_id = Column(Integer, nullable=False)
    username = Column(String(100), nullable=False)
    display_name = Column(String(100), nullable=False)
    downloaded_at = Column(DateTime, default=datetime.utcnow, nullable=False)


class ExportJobOut(BaseModel):
    category_name: Optional[str] = None
    downloaders: list[str] = Field(default_factory=list)
    period_type: str = "month"
    weeks: Optional[list[int]] = None
    id:              int
    clean_job_id:    Optional[int] = None
    months:          Optional[list[int]] = None
    category_code:   Optional[str] = None
    platforms:       Optional[list[str]] = None
    filename_prefix: str
    status:          str
    filename:        Optional[str]
    token:           Optional[str]
    rows:            Optional[int]
    pending_rows:    Optional[int]
    error_msg:       Optional[str]
    created_at:      datetime

    @field_serializer("created_at")
    def serialize_created_at(self, value: datetime | None):
        return format_beijing_datetime(value)

    model_config = {"from_attributes": True}


class WorkbenchExportJob(Base):
    __tablename__ = "workbench_export_jobs"

    id               = Column(Integer, primary_key=True, index=True)
    status           = Column(String(20), default="pending")   # pending/running/done/error
    progress         = Column(SmallInteger, default=0)          # 0-100
    category_code    = Column(String(50), nullable=True)
    platform         = Column(String(50), nullable=True)
    month            = Column(Integer, nullable=True)
    params           = Column(JSON, nullable=True)
    file_token       = Column(String(64), nullable=True)
    filename         = Column(String(500), nullable=True)
    downloaders      = Column(JSON, nullable=True)
    last_download_at = Column(DateTime, nullable=True)
    error_msg        = Column(Text, nullable=True)
    created_at       = Column(DateTime, default=datetime.utcnow)
    finished_at      = Column(DateTime, nullable=True)


class HistoricalImportJob(Base):
    __tablename__ = "historical_import_jobs"

    id             = Column(Integer, primary_key=True, index=True)
    status         = Column(String(20), nullable=False, default="pending")   # pending/running/done/error/cancelled
    progress       = Column(SmallInteger, nullable=False, default=0)
    stage          = Column(String(30), nullable=False, default="pending")
    stage_label    = Column(String(100), nullable=False, default="等待处理")
    import_batch   = Column(String(200), nullable=True)
    filename       = Column(String(500), nullable=True)
    total_files    = Column(Integer, nullable=False, default=0)
    processed_files = Column(Integer, nullable=False, default=0)
    total_rows     = Column(Integer, nullable=True)
    processed_rows = Column(Integer, nullable=False, default=0)
    success_rows   = Column(Integer, nullable=False, default=0)
    created_rows   = Column(Integer, nullable=False, default=0)
    updated_rows   = Column(Integer, nullable=False, default=0)
    error_rows     = Column(Integer, nullable=False, default=0)
    files_data     = Column(JSON, nullable=True)
    result_data    = Column(JSON, nullable=True)
    error_msg      = Column(Text, nullable=True)
    created_at     = Column(DateTime, default=datetime.utcnow)
    finished_at    = Column(DateTime, nullable=True)


class HistoricalExportJob(Base):
    __tablename__ = "historical_export_jobs"

    id             = Column(Integer, primary_key=True, index=True)
    user_id        = Column(Integer, nullable=True)
    status         = Column(String(20), nullable=False, default="pending")   # pending/running/done/error
    progress       = Column(SmallInteger, nullable=False, default=0)
    import_batch   = Column(String(200), nullable=True)
    category_codes = Column(JSON, nullable=True)
    total_rows     = Column(Integer, nullable=True)
    processed_rows = Column(Integer, nullable=False, default=0)
    filename       = Column(String(500), nullable=True)
    file_token     = Column(String(64), nullable=True, index=True)
    error_msg      = Column(Text, nullable=True)
    created_at     = Column(DateTime, default=datetime.utcnow)
    finished_at    = Column(DateTime, nullable=True)


class UploadConfirmJob(Base):
    __tablename__ = "upload_confirm_jobs"

    id             = Column(Integer, primary_key=True, index=True)
    file_id        = Column(Integer, nullable=True)   # set by background thread after file record is created
    status         = Column(String(20), nullable=False, default="pending")   # pending/running/done/error
    progress       = Column(SmallInteger, nullable=False, default=0)
    filename       = Column(String(500), nullable=True)
    stage          = Column(String(30), nullable=False, default="pending")
    stage_label    = Column(String(100), nullable=False, default="等待处理")
    total_rows     = Column(Integer, nullable=True)
    processed_rows = Column(Integer, nullable=False, default=0)
    inserted_rows  = Column(Integer, nullable=False, default=0)
    skipped_rows   = Column(Integer, nullable=False, default=0)
    result_data    = Column(JSON, nullable=True)   # 完成后存 {file_id, filename, platform, ...}
    error_msg      = Column(Text, nullable=True)
    created_at     = Column(DateTime, default=datetime.utcnow)
    finished_at    = Column(DateTime, nullable=True)


# ─────────────────────────── 用户（登录） ───────────────────────────

class User(Base):
    __tablename__ = "users"

    id              = Column(Integer, primary_key=True, index=True)
    username        = Column(String(100), nullable=False, unique=True)
    hashed_password = Column(String(200), nullable=False)
    name            = Column(String(100), nullable=True)
    phone           = Column(String(50), nullable=True)
    email           = Column(String(100), nullable=True)
    is_active       = Column(SmallInteger, nullable=False, default=1)
    is_admin        = Column(SmallInteger, nullable=False, default=0)
    permissions     = Column(JSON, nullable=True)
    category_permissions = Column(JSON, nullable=True)
    dispatch_export_categories = Column(JSON, nullable=True)
    created_at      = Column(DateTime, default=datetime.utcnow)
    updated_at      = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    last_login_at   = Column(DateTime, nullable=True)


class UserOut(BaseModel):
    id:            int
    username:      str
    name:          Optional[str] = None
    phone:         Optional[str] = None
    email:         Optional[str] = None
    is_active:     int
    is_admin:      int = 0
    permissions:   list[str] = []
    category_permissions: list[str] = []
    dispatch_export_categories: list[str] = []
    created_at:    datetime
    updated_at:    Optional[datetime] = None
    last_login_at: Optional[datetime] = None

    @field_validator("permissions", "category_permissions", "dispatch_export_categories", mode="before")
    @classmethod
    def normalize_permission_lists(cls, value):
        return value or []

    @field_serializer("created_at", "updated_at", "last_login_at")
    def serialize_datetime(self, value: datetime | None):
        return format_beijing_datetime(value)

    model_config = {"from_attributes": True}


# ─────────────────────────── 校正规则 ───────────────────────────

class CorrectionRule(Base):
    __tablename__ = "correction_rules"

    id            = Column(Integer, primary_key=True, index=True)
    name          = Column(String(100), nullable=False)
    category_code = Column(String(100))
    brand_code    = Column(String(100))
    model_id      = Column(Integer)
    attr_name     = Column(String(200))
    attr_value    = Column(String(200))
    target        = Column(Enum('sales_qty', 'sales_amount', 'both', name='correction_target'), nullable=False)
    rule_type     = Column(Enum('multiply', 'offset', name='correction_rule_type'), nullable=False)
    value         = Column(Numeric(12, 4), nullable=False)
    priority      = Column(Integer, nullable=False, default=100)
    is_active     = Column(SmallInteger, nullable=False, default=1)
    created_at    = Column(DateTime, default=datetime.utcnow)
    updated_at    = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


# ─── P8: Dispatch Tables ──────────────────────────────────────

class DispatchRule(Base):
    __tablename__ = "dispatch_rules"

    id = Column(Integer, primary_key=True, index=True)
    category_code = Column(String(50), nullable=False, index=True)
    platform = Column(String(50), nullable=True)
    field = Column(String(50), nullable=False)
    match_type = Column(String(20), nullable=False)
    value = Column(String(200), nullable=False)
    item_name_keyword = Column(String(200), nullable=True)
    priority = Column(Integer, nullable=False, default=100)
    is_active = Column(SmallInteger, nullable=False, default=1)
    created_at = Column(DateTime, default=datetime.utcnow)


class DispatchBatch(Base):
    __tablename__ = "dispatch_batches"

    id = Column(Integer, primary_key=True, index=True)
    file_id = Column(Integer, ForeignKey("upload_files.id", ondelete="SET NULL"), nullable=True)
    batch_key = Column(String(64), nullable=True, index=True, comment='上传批次标识；为空表示单文件分发')
    status = Column(String(20), nullable=False, default="running")
    total_rows = Column(Integer, nullable=True)
    dispatched_rows = Column(Integer, nullable=True)
    unmatched_rows = Column(Integer, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    finished_at = Column(DateTime, nullable=True)

    file = relationship("UploadFileRecord")
    items = relationship("DispatchItem", back_populates="batch", cascade="all, delete-orphan")


class DispatchItem(Base):
    __tablename__ = "dispatch_items"
    __table_args__ = (
        UniqueConstraint('batch_id', 'raw_data_id', 'category_code', name='uq_dispatch_items_batch_row_category'),
        Index("idx_dispatch_items_raw_category_id", "raw_data_id", "category_code", "id"),
    )

    id = Column(Integer, primary_key=True, index=True)
    batch_id = Column(Integer, ForeignKey("dispatch_batches.id", ondelete="CASCADE"), nullable=False, index=True)
    raw_data_id = Column(Integer, ForeignKey("raw_data.id", ondelete="SET NULL"), nullable=True)
    category_code = Column(String(50), nullable=False, index=True)
    matched_rule_id = Column(Integer, nullable=True)

    batch = relationship("DispatchBatch", back_populates="items")


class DispatchRedispatchJob(Base):
    __tablename__ = "dispatch_redispatch_jobs"

    id              = Column(Integer, primary_key=True, index=True)
    category_code   = Column(String(50), nullable=False, index=True)
    skip_contained  = Column(SmallInteger, nullable=False, default=0)  # 1=跳过最新已完成批次已含目标品类的文件
    status          = Column(String(20), nullable=False, default="pending")  # pending/running/done/error
    total_batches   = Column(Integer, nullable=False, default=0)
    done_batches    = Column(Integer, nullable=False, default=0)
    success_batches = Column(Integer, nullable=False, default=0)
    failed_batches  = Column(Integer, nullable=False, default=0)
    skipped_batches = Column(Integer, nullable=False, default=0)
    error_msg       = Column(Text, nullable=True)
    created_by      = Column(String(100), nullable=True)
    created_at      = Column(DateTime, default=datetime.utcnow)
    finished_at     = Column(DateTime, nullable=True)

    items = relationship("DispatchRedispatchJobItem", back_populates="job", cascade="all, delete-orphan")


class DispatchRedispatchJobItem(Base):
    __tablename__ = "dispatch_redispatch_job_items"
    __table_args__ = (
        UniqueConstraint('job_id', 'batch_id', name='uq_redispatch_job_batch'),
    )

    id              = Column(Integer, primary_key=True, index=True)
    job_id          = Column(Integer, ForeignKey("dispatch_redispatch_jobs.id", ondelete="CASCADE"), nullable=False, index=True)
    batch_id        = Column(Integer, nullable=False, index=True)
    file_id         = Column(Integer, nullable=True, index=True)
    status          = Column(String(20), nullable=False, default="pending")  # pending/running/done/error/skipped
    new_batch_id    = Column(Integer, nullable=True)
    dispatched_rows = Column(Integer, nullable=True)
    unmatched_rows  = Column(Integer, nullable=True)
    error_msg       = Column(Text, nullable=True)
    created_at      = Column(DateTime, default=datetime.utcnow)
    finished_at     = Column(DateTime, nullable=True)

    job = relationship("DispatchRedispatchJob", back_populates="items")


class CorrectionRuleIn(BaseModel):
    name:          str
    category_code: Optional[str] = None
    brand_code:    Optional[str] = None
    model_id:      Optional[int] = None
    attr_name:     Optional[str] = None
    attr_value:    Optional[str] = None
    target:        str  # 'sales_qty' | 'sales_amount' | 'both'
    rule_type:     str  # 'multiply' | 'offset'
    value:         float
    priority:      int = 100
    is_active:     int = 1


class CorrectionRuleOut(CorrectionRuleIn):
    id: int
    created_at: Optional[datetime] = None

    @field_serializer("created_at")
    def serialize_created_at(self, value: datetime | None):
        return format_beijing_datetime(value)

    model_config = {"from_attributes": True}


# ─── P8: Dispatch Pydantic Schemas ───────────────────────────

class DispatchRuleIn(BaseModel):
    category_code: str
    platform: Optional[str] = None
    field: str
    match_type: str
    value: str
    item_name_keyword: Optional[str] = None
    priority: int = 100
    is_active: bool = True


class DispatchRuleOut(BaseModel):
    model_config = {"from_attributes": True}

    id: int
    category_code: str
    platform: Optional[str]
    field: str
    match_type: str
    value: str
    item_name_keyword: Optional[str]
    priority: int
    is_active: int
    created_at: Optional[datetime]

    @field_serializer("created_at")
    def serialize_created_at(self, value: datetime | None):
        return format_beijing_datetime(value)


class DispatchBatchOut(BaseModel):
    model_config = {"from_attributes": True}

    id: int
    file_id: Optional[int]
    batch_key: Optional[str] = None
    status: str
    total_rows: Optional[int]
    dispatched_rows: Optional[int]
    unmatched_rows: Optional[int]
    created_at: Optional[datetime]
    finished_at: Optional[datetime]

    @field_serializer("created_at", "finished_at")
    def serialize_datetime(self, value: datetime | None):
        return format_beijing_datetime(value)


class DispatchRedispatchIn(BaseModel):
    batch_ids: list[int]
    category_code: str
    skip_contained: bool = False


class DispatchRedispatchItemOut(BaseModel):
    model_config = {"from_attributes": True}

    id: int
    batch_id: int
    file_id: Optional[int]
    status: str
    new_batch_id: Optional[int]
    dispatched_rows: Optional[int]
    unmatched_rows: Optional[int]
    error_msg: Optional[str]
    finished_at: Optional[datetime]

    @field_serializer("finished_at")
    def serialize_finished_at(self, value: datetime | None):
        return format_beijing_datetime(value)


class DispatchRedispatchJobOut(BaseModel):
    model_config = {"from_attributes": True}

    id: int
    category_code: str
    skip_contained: int
    status: str
    total_batches: int
    done_batches: int
    success_batches: int
    failed_batches: int
    skipped_batches: int
    error_msg: Optional[str]
    created_by: Optional[str]
    created_at: Optional[datetime]
    finished_at: Optional[datetime]

    @field_serializer("created_at", "finished_at")
    def serialize_datetime(self, value: datetime | None):
        return format_beijing_datetime(value)


# ─── P9: Column Templates ─────────────────────────────────────

class ColumnTemplate(Base):
    __tablename__ = "column_templates"
    __table_args__ = (UniqueConstraint('module', 'name', name='uq_module_template_name'),)

    id              = Column(Integer, primary_key=True, autoincrement=True)
    name            = Column(String(100), nullable=False)
    module          = Column(String(20), nullable=False, server_default='sales')
    platform        = Column(String(50), nullable=True)
    col_fingerprint = Column(String(64), nullable=True)
    mapping         = Column(JSON, nullable=False)
    ignore_columns  = Column(JSON, nullable=True)
    is_builtin      = Column(SmallInteger, nullable=False, default=0)
    created_at      = Column(DateTime, default=datetime.utcnow)
    updated_at      = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class ColumnTemplateOut(BaseModel):
    model_config = {"from_attributes": True}

    id: int
    name: str
    module: str
    platform: Optional[str]
    col_fingerprint: Optional[str]
    mapping: dict
    ignore_columns: Optional[list]
    is_builtin: int
    updated_at: Optional[datetime]

    @field_serializer("updated_at")
    def serialize_updated_at(self, value: datetime | None):
        return format_beijing_datetime(value)


class ColumnTemplateIn(BaseModel):
    name: str
    module: str = 'sales'
    platform: Optional[str] = None
    mapping: dict
    ignore_columns: list[str] = []

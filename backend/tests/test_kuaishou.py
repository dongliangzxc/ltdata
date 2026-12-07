from decimal import Decimal

import pytest

from app.services.price_values import price_range


@pytest.mark.parametrize("value,expected", [
    ("168.00 - 175.00", (Decimal("168"), Decimal("175"))),
    ("0～0", (Decimal(0), Decimal(0))),
    ("99", None), ("175-168", None), ("-1-10", None),
    ("1-10000000000", None), ("1-NaN", None), ("1-2-3", None), (None, None),
])
def test_price_range(value, expected):
    assert price_range(value) == expected


import csv
import io
from datetime import datetime
from fastapi import FastAPI
from fastapi.testclient import TestClient
from app.api import upload
from app.models.database import get_db
from app.models.schemas import Category, RawDataRecord, UploadFileRecord, DispatchRule, DispatchItem
from app.services.kuaishou import MAPPING
from app.services.excel_parser import iter_mapped_chunks
from app.services.filename_metadata import parse_filename_metadata
from app.services.upload_validation import inspect_upload_values
from app.utils.url_utils import extract_item_id


def source(tmp_path, prices=("168.00 - 175.00", "99.00")):
    path = tmp_path / "飞瓜快手_热门商品榜_月榜_智能摄像头_202607.csv"
    with path.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(MAPPING))
        writer.writeheader()
        for index, price in enumerate(prices):
            writer.writerow({"商品名称": f"商品{index}", "商品价格": price, "预估直播销量": 10,
                             "预估直播销售额": 1500.25, "品牌": "", "店铺名称": "测试店",
                             "商品链接": f"https://app.kwaixiaodian.com/merchant/shop/detail?id=000{index}",
                             "商品图片链接": "https://example.test/image.jpg", "排名": index + 1})
    return path


def test_filename_uses_export_period_and_explicit_alias(db):
    db.add(Category(code="camera", name="监控摄像头")); db.commit()
    hints = parse_filename_metadata("飞瓜快手_热门商品榜_月榜_智能摄像头_202607.xls", db)
    assert (hints.month, hints.platform, hints.category_code, hints.country_code) == (202607, "kuaishou", "camera", "CN")


def test_unknown_category_and_ambiguous_month_are_not_guessed(db):
    hints = parse_filename_metadata("飞瓜快手_热门商品榜_月榜_未知品类_202607.xls", db)
    assert hints.category_code is None and hints.warnings
    hints = parse_filename_metadata("飞瓜快手_热门商品榜_月榜_202606_智能摄像头_202607.xls", db)
    assert hints.month is None and hints.month_ambiguous


@pytest.mark.parametrize("url,expected", [
    ("https://app.kwaixiaodian.com/merchant/shop/detail?id=000123", ("kuaishou", "000123")),
    ("https://app.kwaixiaodian.com/merchant/shop/detail?id=1&id=2", None),
    ("https://app.kwaixiaodian.com.evil.test/merchant/shop/detail?id=1", None),
    ("https://app.kwaixiaodian.com/merchant/shop/detail?id=abc", None),
    ("https://app.kwaixiaodian.com/merchant/shop/detail", None),
])
def test_kuaishou_item_ids(url, expected):
    assert extract_item_id(url) == expected


def test_parser_keeps_original_price_and_derives_string_id(tmp_path):
    rows = list(iter_mapped_chunks(source(tmp_path), MAPPING, [], tolerate_invalid_numbers=True, source_platform="kuaishou"))[0][0]
    assert rows[0]["price_raw"] == "168.00 - 175.00" and rows[0]["price"] is None
    assert rows[1]["price_raw"] == "99.00" and rows[1]["price"] == 99
    assert rows[0]["item_id"] == "0000" and rows[0]["platform"] == "kuaishou"
    assert rows[0]["extra_data"]["排名"] == "1"


def test_valid_ranges_do_not_trigger_numeric_warnings(tmp_path):
    result = inspect_upload_values(source(tmp_path), MAPPING, [], filename_month=202607, filename_platform="kuaishou")
    assert result["issue_count"] == 0


@pytest.mark.parametrize("price", ["200-100", "NaN", "100-未知", "100-999999999999"])
def test_invalid_prices_are_warned(tmp_path, price):
    result = inspect_upload_values(source(tmp_path, [price]), MAPPING, [], filename_month=202607, filename_platform="kuaishou")
    assert result["counts"]["invalid_number"] == 1


def test_range_allowance_does_not_change_other_uploads(tmp_path):
    path = source(tmp_path, ["100-200"])
    mapping = {"商品价格": "price"}
    result = inspect_upload_values(path, mapping, [])
    assert result["counts"]["invalid_number"] == 1


def test_shared_dispatch_and_exports_keep_source_category_and_price(db):
    from app.api.dispatch_api import _execute_category_dispatch, _build_fallback_row, _build_export_row
    from app.services.exporter import _base_row
    from app.models.schemas import ColumnTemplate
    db.add_all([Category(code="camera", name="监控摄像头"), Category(code="other", name="其他")])
    file = UploadFileRecord(filename="快手.xls", platform="kuaishou", status="done")
    db.add(file); db.flush()
    raw = RawDataRecord(file_id=file.id, platform="kuaishou", source_category_code="camera",
                        source_category_name="监控摄像头", item_name="其他", price_raw="168.00 - 175.00")
    db.add(raw)
    db.add(DispatchRule(category_code="other", field="item_name", match_type="contains", value="其他", is_active=1))
    db.commit()
    batch = _execute_category_dispatch(db, file.id, None)
    assert batch.dispatched_rows == 1
    assert [row.category_code for row in db.query(DispatchItem).filter_by(batch_id=batch.id)] == ["camera"]
    assert _build_fallback_row(raw, file)["价格"] == "168.00 - 175.00"
    template = ColumnTemplate(mapping=MAPPING, ignore_columns=[])
    assert _build_export_row(raw, file, template)["商品价格"] == "168.00 - 175.00"
    assert _base_row(raw)["price"] == "168.00 - 175.00"
    again = _execute_category_dispatch(db, file.id, "camera")
    assert again.dispatched_rows == 1
    from fastapi import HTTPException
    with pytest.raises(HTTPException) as error:
        _execute_category_dispatch(db, file.id, "no_rules_or_source")
    assert error.value.status_code == 400


def test_old_numeric_export_stays_numeric():
    from app.services.exporter import _base_row
    assert _base_row(RawDataRecord(price=Decimal("99.00")))["price"] == Decimal("99.00")


def test_published_item_preserves_range_without_replacing_average():
    from tests.test_publisher import _row
    from app.services.publisher import _build_published_item_params
    result = _build_published_item_params(_row(platform="kuaishou", price=None, price_raw="168 - 175"), 1, datetime.utcnow())
    assert result["price"] is None and result["price_raw"] == "168 - 175"
    assert result["calc_price"] == Decimal("199.00")


def test_headers_use_kuaishou_mapping_without_touching_old_templates(db, tmp_path, monkeypatch):
    from app.models.schemas import ColumnTemplate
    db.add(Category(code="camera", name="监控摄像头"))
    db.add(ColumnTemplate(name="天猫/淘宝月报", platform="tmall", mapping={"价格": "price"}, is_builtin=1)); db.commit()
    monkeypatch.setattr(upload.settings, "UPLOAD_DIR", str(tmp_path / "uploads"))
    app = FastAPI(); app.include_router(upload.router); app.dependency_overrides[get_db] = lambda: db
    path = source(tmp_path)
    with TestClient(app) as client:
        result = client.post("/api/upload/headers", files={"file": (path.name, path.read_bytes())})
    assert result.status_code == 200
    body = result.json()
    assert body["suggested_template"]["mapping"]["预估直播销量"] == "sales_qty"
    assert body["filename_hints"]["category_code"] == "camera"
    assert db.query(ColumnTemplate).count() == 1


def test_same_headers_do_not_enable_kuaishou_for_other_platforms(tmp_path):
    row = list(iter_mapped_chunks(source(tmp_path), MAPPING, [], tolerate_invalid_numbers=True))[0][0][0]
    assert "price_raw" not in row and row["item_id"] is None


def test_import_repeat_and_conflict_roll_back_whole_file(db, tmp_path, monkeypatch):
    from sqlalchemy.orm import sessionmaker
    from app.models.schemas import UploadConfirmJob
    monkeypatch.setattr(upload, "SessionLocal", sessionmaker(bind=db.get_bind()))
    monkeypatch.setattr(upload.settings, "UPLOAD_DIR", str(tmp_path / "storage"))
    monkeypatch.setattr(upload, "_is_upload_job_cancelled", lambda _id: False)
    monkeypatch.setattr(upload, "_get_upload_job_progress_state", lambda _id: {})
    def progress(session, job, **values):
        for key, value in values.items():
            if value is not None:
                setattr(job, key, value)
        if values.get("status") == "error":
            session.commit()
    monkeypatch.setattr(upload, "_update_upload_job_progress", progress)
    def run(prices):
        path = source(tmp_path, prices)
        job = UploadConfirmJob(filename=path.name, status="pending")
        db.add(job); db.commit(); job_id = job.id
        upload._run_upload_confirm_thread(job_id, str(path), path.name, MAPPING, [], None, None,
            country_code="CN", filename_platform="kuaishou", filename_month=202607,
            filename_category_code="camera", filename_category_name="监控摄像头")
        db.expire_all()
        return db.get(UploadConfirmJob, job_id)
    first = run(["168 - 175", "99.00"])
    assert first.status == "done" and first.result_data["inserted"] == 2
    repeat = run(["168 - 175", "99.00"])
    assert repeat.status == "done" and repeat.result_data["inserted"] == 0 and repeat.result_data["skipped"] == 2
    conflict = run(["168 - 175", "100.00", "20.00"])
    assert conflict.status == "error" and "冲突" in conflict.error_msg
    assert db.query(RawDataRecord).count() == 2
    assert db.query(UploadFileRecord).count() == 2


def test_price_migration_is_idempotent_and_preserves_legacy_values(tmp_path, monkeypatch):
    import importlib.util
    from pathlib import Path
    import sqlalchemy as sa
    from alembic.migration import MigrationContext
    from alembic.operations import Operations
    path = Path(__file__).parents[1] / "alembic/versions/p84a1b2c3d4e5_kuaishou_prices.py"
    spec = importlib.util.spec_from_file_location("ks_price_migration", path)
    migration = importlib.util.module_from_spec(spec); spec.loader.exec_module(migration)
    main = sa.create_engine(f"sqlite:///{tmp_path / 'main.db'}")
    analytics = sa.create_engine(f"sqlite:///{tmp_path / 'analysis.db'}")
    with main.begin() as c:
        c.exec_driver_sql("CREATE TABLE raw_data (id INTEGER PRIMARY KEY, price NUMERIC)")
        c.exec_driver_sql("INSERT INTO raw_data VALUES (1, 99)")
    with analytics.begin() as c:
        c.exec_driver_sql("CREATE TABLE published_items (id INTEGER PRIMARY KEY, price NUMERIC)")
        c.exec_driver_sql("INSERT INTO published_items VALUES (1, 99)")
    monkeypatch.setattr(migration, "analytics_engine", analytics)
    with main.begin() as c:
        monkeypatch.setattr(migration, "op", Operations(MigrationContext.configure(c)))
        migration.upgrade(); migration.upgrade()
        assert c.exec_driver_sql("SELECT price, price_raw FROM raw_data").one() == (99, None)
        c.exec_driver_sql("UPDATE raw_data SET price_raw='99 - 100'")
        with pytest.raises(RuntimeError, match="价格原文"):
            migration.downgrade()
        c.exec_driver_sql("UPDATE raw_data SET price_raw=NULL")
        migration.downgrade()
        assert c.exec_driver_sql("SELECT price FROM raw_data").scalar() == 99
    assert "price_raw" not in {col["name"] for col in sa.inspect(analytics).get_columns("published_items")}


def test_global_reviewed_endpoint_returns_original_interval(db):
    from app.api.match_api import router
    from app.models.schemas import CleanJobRecord, MatchResult, ModelRecord
    file = UploadFileRecord(filename="快手.xls", platform="kuaishou", status="done")
    db.add(file); db.flush()
    job = CleanJobRecord(file_ids=[file.id], rules={}, status="reviewing", category_code="camera", platform="kuaishou")
    model = ModelRecord(category_code="camera", brand_code="TEST", model_code="M1", status="active")
    db.add_all([job, model]); db.flush()
    raw = RawDataRecord(file_id=file.id, platform="kuaishou", month=202607, item_id="123", item_name="区间价商品", price_raw="168.00 - 175.00")
    db.add(raw); db.flush()
    db.add(MatchResult(clean_job_id=job.id, raw_data_id=raw.id, model_id=model.id, match_status="matched", matched_by="auto"))
    db.commit()
    app = FastAPI(); app.include_router(router); app.dependency_overrides[get_db] = lambda: db
    from app.core.auth_deps import get_current_user
    from types import SimpleNamespace
    app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(is_admin=1, category_permissions=[])
    with TestClient(app) as client:
        response = client.get(f"/api/match/reviewed?clean_job_id={job.id}")
    assert response.status_code == 200
    row = response.json()["items"][0]
    assert row["price_raw"] == "168.00 - 175.00" and row["price"] is None


def test_analytics_export_extends_only_rows_with_original_prices(tmp_path, monkeypatch):
    from app.services.analytics_service import write_detail_export_file
    from app.core.config import settings
    from openpyxl import load_workbook
    monkeypatch.setattr(settings, "EXPORT_DIR", str(tmp_path))
    _, _, path = write_detail_export_file([{"price":99, "platform":"jd"}])
    book = load_workbook(path); headers = [cell.value for cell in book.active[1]]
    assert "商品价格原文" not in headers
    _, _, path = write_detail_export_file([{"price":None, "price_raw":"168 - 175", "platform":"kuaishou"}])
    book = load_workbook(path); headers = [cell.value for cell in book.active[1]]
    assert book.active.cell(2, headers.index("商品价格原文") + 1).value == "168 - 175"

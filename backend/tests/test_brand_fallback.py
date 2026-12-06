"""Regression across export, publishing, legacy analytics and URL auto-creation."""
import io

import pytest
from openpyxl import load_workbook

from app.models.schemas import BrandRecord, ModelRecord
from app.models.analytics_db import PublishedItem
from app.services.exporter import export_match_job
from app.services.publisher import run_publish
from app.services.analytics_service import get_analytics_detail_rows, get_analytics_summary
from app.services.url_mapping_importer import ImportModelLookup
from tests.test_exporter import _seed as seed_export, export_dir
from tests.test_publisher_batches import _seed as seed_publish, analytics_db
from tests.test_workbench_api import client_and_db, _seed_published


NAMES = [None, "", " \t\r\n", "\u3000\u00a0", " 品牌全名 "]


@pytest.mark.parametrize("name", NAMES)
def test_regular_export_brand_uses_nonblank_value(db, export_dir, name):
    job = seed_export(db)
    db.query(ModelRecord).one().brand_name = name
    db.commit()
    file = export_match_job(db, job)[0]["path"]
    rows = list(load_workbook(file)["耳机-已处理"].values)
    assert dict(zip(rows[0], rows[1]))["入库品牌"] == ((name or "").strip() or "sony")
    assert db.query(ModelRecord).one().brand_name == name


@pytest.mark.parametrize("name", NAMES)
def test_publish_and_legacy_analytics_brand(db, analytics_db, name):
    job, model = seed_publish(db, count=1)
    db.get(ModelRecord, model).brand_name = name
    db.commit()
    run_publish(db, analytics_db, job)
    published = analytics_db.query(PublishedItem).one()
    expected = (name or "").strip() or "B"
    assert published.brand_name == expected
    # Existing analytics rows need read-time fallback too, without republishing.
    published.brand_name = name
    analytics_db.commit()
    assert get_analytics_detail_rows(analytics_db)[0]["brand_name"] == expected
    summary = get_analytics_summary(analytics_db, group_by="brand")
    assert summary["rows"][0]["dimension_name"] == expected


@pytest.mark.parametrize("name", NAMES)
def test_url_import_auto_created_model_has_brand_name(db, name):
    db.add(BrandRecord(brand_code="明基", brand_name=name))
    db.commit()
    rows = [dict(brand_code="明基", model_code="E585", series=None)]
    ImportModelLookup(db, rows, "projector", False).create_missing(rows)
    db.flush()
    assert db.query(ModelRecord).one().brand_name == ((name or "").strip() or "明基")
    assert db.query(BrandRecord).one().brand_name == name


@pytest.mark.parametrize("name", NAMES)
def test_workbench_background_download_and_list_brand(client_and_db, tmp_path, name):
    from sqlalchemy.orm import sessionmaker
    from app.api import workbench_api as api
    from app.models.schemas import WorkbenchExportJob

    client, db, monkeypatch = client_and_db
    _seed_published(db)
    db.query(PublishedItem).update({PublishedItem.brand_name: name})
    job = WorkbenchExportJob(status="pending")
    db.add(job)
    db.commit()
    monkeypatch.setattr(api, "SessionLocal", sessionmaker(bind=db.get_bind()))
    monkeypatch.setattr(api, "AnalyticsSession", sessionmaker(bind=db.get_bind()))
    monkeypatch.setattr(api, "_EXPORT_DIR", tmp_path)
    api._run_wb_export_thread(job.id, {})
    db.expire_all()
    assert db.get(WorkbenchExportJob, job.id).status == "done"
    book = load_workbook(next(tmp_path.glob("*.xlsx")))
    rows = list(book.active.values)
    for values in rows[1:]:
        row = dict(zip(rows[0], values))
        assert row["品牌名称"] == ((name or "").strip() or row["品牌代码"])
    response = client.get("/api/workbench/data")
    assert response.status_code == 200
    for row in response.json()["items"]:
        assert row["brand_name"] == ((name or "").strip() or row["brand_code"])

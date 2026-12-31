from io import BytesIO
from pathlib import Path
import runpy
import pytest
from openpyxl import load_workbook
from sqlalchemy import create_engine, inspect, text
from app.models import analytics_db as analytics_module
from app.models.analytics_db import PublishedItem, PublishedItemSpec
from app.models.schemas import Category, CleanJobRecord, MatchResult, ModelSpec, RawDataRecord
from app.services import publisher, monthly_reports as reports
from tests.test_publisher_batches import analytics_db, _seed
from tests.monthly_report_fixtures import seed


@pytest.mark.parametrize("replacement", ["55", None])
def test_overwrite_removes_previous_job_specs(db, analytics_db, replacement):
    first, mid = _seed(db, 1)
    old = db.query(MatchResult).one()
    old.task_specs = {"尺寸": "75"}
    db.commit()
    publisher.run_publish(db, analytics_db, first)
    second = CleanJobRecord(status="done", file_ids=[])
    db.add(second)
    db.flush()
    db.query(ModelSpec).delete()
    db.add(MatchResult(clean_job_id=second.id, raw_data_id=old.raw_data_id, model_id=mid,
                       match_status="confirmed", matched_by="manual",
                       task_specs={"尺寸": replacement} if replacement else None))
    db.commit()
    for _ in range(2):
        assert publisher.run_publish(db, analytics_db, second.id)["published_count"] == 1
        assert analytics_db.query(PublishedItem).one().clean_job_id == second.id
        assert [s.spec_value for s in analytics_db.query(PublishedItemSpec)] == ([replacement] if replacement else [])


def test_two_markets_and_no_implicit_blending(db, analytics_db):
    job, _ = _seed(db, 2)
    db.add(Category(code="TV", name="电视"))
    db.get(CleanJobRecord, job).category_code="TV"
    a,b = db.query(RawDataRecord).order_by(RawDataRecord.id)
    a.country_code, b.country_code = "US", "DE"
    b.item_id=a.item_id
    a.sales_qty, b.sales_qty = 10,30
    db.commit()
    assert publisher.run_publish(db, analytics_db, job)["published_count"] == 2
    cat = db.query(Category).one()
    design = reports.Design(basis="original", sheets=[dict(name="品牌", row="brand", metrics=["qty"])])
    with pytest.raises(ValueError, match="多个市场"):
        reports.generate(db, analytics_db, cat, a.month, design)
    for market, qty in (("US",10), ("DE",30)):
        design.market = market
        result = reports.generate(db, analytics_db, cat, a.month, design)
        assert result["sheets"][0]["rows"][-1][1] == qty


def test_null_and_true_zero_stay_distinct_in_export(db, analytics_db):
    seed(db, analytics_db, "unused")
    item = analytics_db.get(PublishedItem,2)
    item.sales_amount = None
    analytics_db.commit()
    design = reports.Design(sheets=[dict(name="样本",row="brand",metrics=["qty","amount","avg","amount_share","amount_mom"])])
    def run():
        return reports.generate(db, analytics_db, db.query(Category).filter_by(code="lock").one(),202601,design)
    result = run()
    rows={r[0]:r[1:] for r in result["sheets"][0]["rows"]}
    assert rows["乙"] == [10,None,None,None,None]
    assert rows["合计"] == [50,None,None,None,None]
    assert rows["甲"][3] is None and "缺销额1" in result["warnings"][0]
    wb=load_workbook(BytesIO(reports.workbook(result)))
    assert "缺销额1" in wb.active["A2"].value and wb.active["C6"].value is None
    item.sales_amount=0
    analytics_db.commit()
    result = run()
    assert not result["warnings"]
    assert next(r for r in result["sheets"][0]["rows"] if r[0]=="乙")[1:4] == [10,0,0]


def test_migration_preserves_ids_is_repeatable_and_guards_rollback(monkeypatch):
    engine = create_engine("sqlite://")
    monkeypatch.setattr(analytics_module,"analytics_engine",engine)
    module=runpy.run_path(str(Path(__file__).resolve().parents[1]/"alembic/versions/market_scope_20261231.py"))
    with engine.begin() as c:
        c.exec_driver_sql("CREATE TABLE published_items(id INTEGER PRIMARY KEY,platform TEXT,item_id TEXT,month INTEGER,week_of_month INTEGER,CONSTRAINT uq_published_item UNIQUE(platform,item_id,month,week_of_month))")
        c.exec_driver_sql("INSERT INTO published_items VALUES(81,'jd','same',202612,0)")
    module["upgrade"]()
    module["upgrade"]()
    with engine.begin() as c:
        assert c.execute(text("SELECT id,country_code FROM published_items")).one()==(81,"")
        c.exec_driver_sql("INSERT INTO published_items VALUES(82,'jd','same',202612,0,'DE')")
    with pytest.raises(RuntimeError):
        module["downgrade"]()
    with engine.begin() as c:
        c.exec_driver_sql("DELETE FROM published_items WHERE id=82")
    module["downgrade"]()
    assert "country_code" not in {x["name"] for x in inspect(engine).get_columns("published_items")}


def test_explicit_legacy_reconciliation_discloses_missing_fields(db, analytics_db):
    seed(db, analytics_db, "unused")
    analytics_db.get(PublishedItem, 2).sales_amount = None
    analytics_db.commit()
    design = reports.Design(missing="legacy_zero", sheets=[dict(name="对账", row="brand", metrics=["amount", "avg"])])
    result = reports.generate(db, analytics_db, db.query(Category).filter_by(code="lock").one(), 202601, design)
    assert next(r for r in result["sheets"][0]["rows"] if r[0] == "乙")[1:] == [0, 0]
    note = load_workbook(BytesIO(reports.workbook(result))).active["A2"].value
    assert "仅供对账" in note and "覆盖率" in note and "缺销额1条" in note

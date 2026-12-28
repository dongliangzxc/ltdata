from datetime import datetime, timedelta
from io import BytesIO
from threading import BoundedSemaphore

from fastapi import FastAPI
from fastapi.testclient import TestClient
from openpyxl import load_workbook
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.api import monthly_reports as api
from app.core.permissions import required_permission_for_path
from app.models.analytics_db import AnalyticsBase, PublishedItem
from app.models.database import Base
from app.models.schemas import User
from tests.monthly_report_fixtures import seed

ROOT = "/api/monthly-reports"
LOCK = ROOT + "/lock"
SHEET = dict(name="品牌", row="brand", column="platform",
             metrics=["qty", "amount", "avg", "qty_share", "qty_yoy", "qty_mom", "amount_share"])
DESIGN = dict(sheets=[SHEET, dict(name="属性", row="spec:室内屏幕", metrics=["qty"])])
BODY = dict(month=202601, design=DESIGN)


@pytest.fixture
def client(tmp_path, monkeypatch):
    def factory(name, base):
        engine = create_engine(f"sqlite:///{tmp_path}/{name}.db")
        base.metadata.create_all(engine)
        return sessionmaker(bind=engine)
    main, data = factory("main", Base), factory("data", AnalyticsBase)
    monkeypatch.setattr(api, "SessionLocal", main)
    monkeypatch.setattr(api, "AnalyticsSession", data)
    with main() as db, data() as analytics:
        seed(db, analytics, "test")
    app = FastAPI()
    app.include_router(api.router)
    def session():
        with main() as db:
            yield db
    def analysis():
        with data() as db:
            yield db
    def user():
        with main() as db:
            return db.get(User, c.uid)
    app.dependency_overrides = {api.get_db: session, api.get_analytics_db: analysis, api.get_current_user: user}
    c = TestClient(app)
    c.uid = 2
    yield c


def run(c, body=BODY, path=LOCK):
    r = c.post(path + "/runs", json=body)
    assert r.status_code == 202, r.text
    url = path + "/runs/" + r.json()["id"]
    return url, c.get(url).json()


def test_pivot_and_snapshot(client):
    url, result = run(client)
    assert result["status"] == "done"
    first, second = result["result"]["sheets"]
    rows = {r[0]: r[1:] for r in first["rows"]}
    assert rows["甲"][:7] == pytest.approx([30, 300, 10, .75, 5, 2, .5])
    assert rows["乙"][4:6] == [None, None]
    assert rows["合计"][-7:] == pytest.approx([50, 800, 16, 1, 9, 4, 1])
    assert {tuple(r) for r in second["rows"]} == {("带屏", 40), ("（未填写）", 10), ("合计", 50)}
    with api.AnalyticsSession() as a:
        a.get(PublishedItem, 1).corrected_sales_qty = 900
        a.commit()
    wb = load_workbook(BytesIO(client.get(url + "/download").content))
    assert wb.sheetnames == ["品牌", "属性"]
    assert wb["属性"]["B6"].value == 50
    assert wb["品牌"]["E6"].number_format == "0.00%"
    assert run(client)[1]["result"]["sheets"][1]["rows"][-1][-1] == 920


def test_filters_original_zero_and_excel_text(client):
    d = dict(DESIGN, basis="original", platforms=["jd"], brands=["甲"])
    assert run(client, dict(BODY, design=d))[1]["result"]["sheets"][0]["rows"][-1][1:4] == [20, 200, 10]
    client.uid = 1
    url, data = run(client, dict(BODY, design=dict(sheets=[SHEET])), ROOT + "/camera")
    assert data["result"]["sheets"][0]["rows"][0][3:6] == [None, None, None]
    assert load_workbook(BytesIO(client.get(url + "/download").content)).active["A4"].data_type == "s"


@pytest.mark.parametrize("change", [dict(name="a/b"), dict(name=" "), dict(name="a"*32), dict(name="'x"),
                                    dict(metrics=[]), dict(row="platform"), dict(row="spec:像素"),
                                    dict(metrics=["qty", "qty"]), dict(metrics=["sql"])])
def test_invalid_sheet(client, change):
    design = dict(sheets=[dict(SHEET, **change)])
    assert client.post(LOCK + "/runs", json=dict(BODY, design=design)).status_code == 422
    assert client.post(LOCK + "/templates", json=dict(name="test", design=design)).status_code == 422


def test_invalid_month_size_and_duplicate(client, monkeypatch):
    assert client.post(LOCK + "/runs", json=dict(BODY, month=202613)).status_code == 422
    for n in [0, 2, 13]:
        assert client.post(LOCK + "/runs", json=dict(BODY, design=dict(sheets=[SHEET]*n))).status_code == 422
    monkeypatch.setattr(api.reports, "MAX_CELLS", 2)
    assert run(client)[1]["status"] == "failed"


def test_template_versions_and_authorization(client):
    route = LOCK + "/templates"
    body = dict(name="月报", design=DESIGN)
    first = client.post(route, json=body).json()
    assert first["version"] == 1
    assert client.post(route, json=body).status_code == 409
    updated = client.post(route, json=dict(first, name="新")).json()
    assert updated["version"] == 2
    assert client.post(route, json=first).status_code == 409
    url = route + "/" + str(first["id"])
    assert client.delete(url + "?version=1").status_code == 409
    client.uid = 1
    assert client.get(LOCK + "/options").json()["templates"] == []
    assert client.delete(url + "?version=2").status_code == 409
    client.uid = 2
    assert client.get(LOCK + "/options").json()["templates"] == [updated]
    assert client.delete(url + "?version=2").status_code == 200
    assert not client.get(LOCK + "/options").json()["templates"]


def test_jobs_and_permissions(client, monkeypatch):
    assert required_permission_for_path(ROOT + "/categories") == "product_management"
    assert client.get(ROOT + "/categories").json() == [dict(code="lock", name="智能门锁")]
    options = client.get(LOCK + "/options").json()
    assert set(options["brands"]) == {"甲", "乙"} and options["months"] == [202601, 202512, 202501]
    assert client.get(ROOT + "/lock2/options").status_code == 403
    assert client.post(ROOT + "/lock2/runs", json=BODY).status_code == 403
    url, _ = run(client)
    client.uid = 3
    assert client.get(url + "/download").status_code == 403
    client.uid = 1
    assert client.get(url).status_code == client.get(url + "/download").status_code == 404
    client.uid = 2
    with api.SessionLocal() as db:
        db.get(api.MonthlyRun, url.split("/")[-1]).created_at = datetime.utcnow() - timedelta(hours=1)
        db.commit()
    assert client.get(url).status_code == 404
    url, res = run(client, dict(BODY, month=202402))
    assert res["status"] == "failed" and client.get(url + "/download").status_code == 409
    monkeypatch.setattr(api, "slots", BoundedSemaphore(0))
    assert client.post(LOCK + "/runs", json=BODY).status_code == 429


def test_legacy_spec_and_explicitly_cleared_value(client):
    from app.models.schemas import MetadataSpec
    from app.models.analytics_db import PublishedItemSpec
    with api.SessionLocal() as db, api.AnalyticsSession() as a:
        db.add(MetadataSpec(category_code="camera", spec_name="使用场景", spec_type="text"))
        db.commit()
        a.add(PublishedItemSpec(published_item_id=9, spec_name="使用场所", spec_value="室外"))
        a.commit()
        client.uid = 1
        body = dict(BODY, design=dict(sheets=[dict(SHEET, row="spec:使用场景")]))
        def label():
            return run(client, body, ROOT + "/camera")[1]["result"]["sheets"][0]["rows"][0][0]
        assert label() == "室外"
        a.add(PublishedItemSpec(published_item_id=9, spec_name="使用场景", spec_value=""))
        a.commit()
        assert label() == "（未填写）"


def test_permission_revocation_and_detached_job(client):
    url, _ = run(client)
    with api.SessionLocal() as db:
        db.get(User, 2).category_permissions = ["camera"]
        db.commit()
    assert client.get(url).status_code == client.get(url + "/download").status_code == 403
    assert client.post(LOCK + "/templates", json=dict(name="x", design=DESIGN)).status_code == 403
    client.uid = 1
    with api.SessionLocal() as db:
        db.query(api.reports.Job).filter_by(id=1).update({"category_code": None})
        db.commit()
    assert client.get(LOCK + "/options").json()["months"] == []
    assert run(client)[1]["status"] == "failed"


def test_measurement_change_and_missing_comparison(client):
    keys = ["amount_yoy", "amount_mom", "avg_yoy", "avg_mom", "avg"]
    body = dict(BODY, design=dict(sheets=[dict(SHEET, column="", metrics=keys)]))
    rows = run(client, body)[1]["result"]["sheets"][0]["rows"]
    assert rows[-1][1:] == pytest.approx([7, 7, -.2, .6, 16])
    assert dict((r[0], r[1:]) for r in rows)["乙"] == [None, None, None, None, 30]


def test_sheet_limits_and_job_failure_recovery(client, monkeypatch):
    sheets = [dict(SHEET, name=str(i)) for i in range(12)]
    data = run(client, dict(BODY, design=dict(sheets=sheets)))[1]["result"]
    assert [s["name"] for s in data["sheets"]] == [str(i) for i in range(12)]
    monkeypatch.setattr(api, "slots", BoundedSemaphore(1))
    with monkeypatch.context() as m:
        def crash(*args):
            raise RuntimeError("private error")
        m.setattr(api.reports, "generate", crash)
        url, err = run(client)
        assert err["status"] == "failed" and "private" not in err["error"]
        assert client.get(url + "/download").status_code == 409
    assert run(client)[1]["status"] == "done"


def test_migration_is_repeatable_and_only_touches_report_tables(tmp_path):
    import importlib.util
    from pathlib import Path
    from alembic.migration import MigrationContext
    from alembic.operations import Operations
    from sqlalchemy import inspect
    path = Path(__file__).parents[1] / "alembic/versions/monthly_reports_20261228.py"
    spec = importlib.util.spec_from_file_location("monthly_migration", path)
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)
    with create_engine(f"sqlite:///{tmp_path}/migration.db").begin() as conn:
        migration.op = Operations(MigrationContext.configure(conn))
        conn.exec_driver_sql("CREATE TABLE existing (id integer)")
        conn.exec_driver_sql("INSERT INTO existing VALUES (1)")
        migration.upgrade()
        migration.upgrade()
        assert set(inspect(conn).get_table_names()) == {"existing", "monthly_templates", "monthly_runs"}
        migration.downgrade()
        assert inspect(conn).get_table_names() == ["existing"]
        assert conn.exec_driver_sql("SELECT id FROM existing").scalar() == 1

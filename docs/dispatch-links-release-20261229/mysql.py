"""Exercise the exact release query on an isolated MySQL 8 network before switching."""
from app.models.database import Base, SessionLocal, engine
from app.models import schemas as s
from app.services.dispatch_links import link_options, link_comparison

assert engine.url.database == "check_qa" and engine.url.host.startswith("dispatch-links-db-")
Base.metadata.create_all(engine)
with SessionLocal() as db:
    def add(month, qty, url, cats=("a",), platform="JD", week=0):
        f = s.UploadFileRecord(filename="qa.xlsx", platform=platform, status="done")
        db.add(f)
        db.flush()
        b = s.DispatchBatch(file_id=f.id, status="done")
        row = s.RawDataRecord(file_id=f.id, country_code="CN", month=month, platform=platform,
                              item_url=url, brand_raw="A%_b", week_of_month=week, sales_qty=qty)
        db.add_all([row, b])
        db.flush()
        for cat in cats:
            db.add(s.DispatchItem(batch_id=b.id, raw_data_id=row.id, category_code=cat))
        db.flush()

    add(202601, 20, "https://example.com/P", ("a","b"))
    add(202601, 10, "https://example.com/P", platform="jd")
    add(202601, 100, "https://example.com/p")
    add(202601, 500, "https://example.com/P", ("b",))
    add(202601, 800, "https://example.com/P", week=1)
    add(202512, 20, "https://example.com/P")
    add(202511, None, "https://example.com/P")
    add(202512, 0, "https://example.com/p")
    db.commit()
    assert link_options(db, ["a"]) == {"months": [202601, 202512, 202511], "platforms":["jd"]}
    def check(page, low=None):
        return link_comparison(db, ["a"], 202601, "jd", "%_b", 30, None, low, None, "change_desc", page, 1)

    first = check(1)
    assert (first["total"], first["sales_qty"]) == (2,130), first
    assert first["rows"][0]["sales"] == [30,20,0,None] and first["rows"][0]["change_pct"] == 50
    assert check(2)["rows"][0]["change_pct"] is None
    assert check(3)["total"] == 2 and check(3)["rows"] == []
    assert check(1, 50)["total"] == 1
    print("MYSQL_LINKS_OK: monthly sales, case, duplicates, escaped brand, scope, windows, pagination, zero, filters")

"""Create disposable browser-test fixtures in the DB selected by DATABASE_URL."""
from app.models.database import Base, engine, SessionLocal
from app.models.schemas import Category, CleanJobRecord, MatchResult, ModelRecord, RawDataRecord, UploadFileRecord, User
from app.core.security import hash_password

assert engine.dialect.name == "sqlite" and engine.url.database.endswith("/qa.db") and "/tmp/luotu-sales-qa-" in engine.url.database
Base.metadata.drop_all(engine)
Base.metadata.create_all(engine)
with SessionLocal() as db:
    db.add(Category(code="headphone", name="耳机"))
    model = ModelRecord(
        brand_code="TEST", model_code="TEST-01", category_code="headphone",
        brand_name="测试品牌", model_name="测试型号",
    )
    db.add(model)
    upload = UploadFileRecord(
        filename="browser-fixture.xlsx", platform="jd", month_range="202612",
        status="done", row_count=2,
    )
    db.add(upload)
    db.flush()
    job = CleanJobRecord(
        file_ids=[upload.id], status="reviewing", category_code="headphone",
        task_name="销量系数隔离验收",
    )
    db.add(job)
    db.add(User(
        username="browser_admin", hashed_password=hash_password("BrowserTest-20261217"),
        name="验收管理员", is_active=1, is_admin=1, permissions=[], category_permissions=[],
    ))
    db.flush()
    db.add(User(username="browser_limited", hashed_password=hash_password("BrowserTest-20261217"),
                name="受限验收", is_active=1, is_admin=0, permissions=["processing_workbench"], category_permissions=["other"]))
    for item_id, name, url, qty, amount in [
        ("overflow-1", "超限测试商品", "https://item.jd.com/overflow-1.html", 10, 10),
        ("valid-1", "正常导入测试商品", "https://item.jd.com/valid-1.html", 10, 20),
    ]:
        raw = RawDataRecord(
            file_id=upload.id, platform="jd", month=202612, item_id=item_id,
            item_url=url, item_name=name, brand_raw="测试品牌", price=100,
            sales_qty=qty, sales_amount=amount,
        )
        db.add(raw)
        db.flush()
        db.add(MatchResult(
            clean_job_id=job.id, raw_data_id=raw.id, model_id=model.id,
            match_status="matched", matched_by="auto", match_source="s1",
            adjusted_price=100,
        ))
    other = CleanJobRecord(file_ids=[upload.id], status="reviewing", category_code="headphone", task_name="798 行独立验收")
    db.add(other)
    db.flush()
    db.bulk_insert_mappings(RawDataRecord, [
        dict(id=10000+n, file_id=upload.id, platform="jd", month=202612, item_id=f"sku-{n}",
             item_url=f"https://item.jd.com/sku-{n}.html", item_name=f"独立测试商品{n}", price=100,
             sales_qty=10, sales_amount=10) for n in range(2, 800)
    ])
    db.bulk_insert_mappings(MatchResult, [
        dict(clean_job_id=other.id, raw_data_id=10000+n, model_id=model.id, match_status="matched",
             matched_by="auto", match_source="s1", adjusted_price=100) for n in range(2, 800)
    ])
    db.commit()
    print(f"prepared clean_job_id={job.id}; 2 isolated rows")

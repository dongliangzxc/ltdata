"""Synthetic QA data only. Duplicate display names intentionally exercise code-level isolation."""
from app.models.analytics_db import PublishedItem, PublishedItemSpec
from app.models.schemas import Category, CleanJobRecord, MetadataSpec, User


def seed(db, analytics, password):
    for name, admin, perms, cats in [
        ("monthly_admin", 1, [], []),
        ("monthly_user", 0, ["product_management"], ["lock"]),
        ("monthly_denied", 0, ["data_management"], ["lock"]),
    ]:
        db.add(User(username=name, name=name, is_admin=admin, permissions=perms,
                    category_permissions=cats, hashed_password=password))
    for i, code in enumerate(["lock", "lock2", "camera"], 1):
        db.add(Category(code=code, name="智能门锁" if i < 3 else "摄像头", sort_order=i))
        db.add(CleanJobRecord(id=i, category_code=code))
        db.add(MetadataSpec(category_code=code, spec_name="室内屏幕" if i == 1 else "像素", spec_type="text"))
    db.commit()
    for i, (job, month, week, brand, platform, qty, amount) in enumerate([
        (1, 202601, 0, "甲", "jd", 20, 200),
        (1, 202601, 0, "乙", "jd", 10, 300),
        (1, 202601, 0, "甲", "tmall", 10, 200),
        (1, 202512, 0, "甲", "jd", 10, 100),
        (1, 202501, 0, "甲", "jd", 5, 100),
        (1, 202501, 0, "乙", "jd", 0, 0),
        (1, 202601, 1, "周报", "jd", 900, 900),
        (2, 202601, 0, "同名", "jd", 800, 800),
        (3, 202601, 0, "=1+1", "jd", 0, 0),
        (99, 202601, 0, "无任务", "jd", 700, 700),
    ], 1):
        analytics.add(PublishedItem(id=i, publish_job_id=i, clean_job_id=job, match_result_id=i,
                      category_name="摄像头" if job == 3 else "智能门锁", platform=platform, item_id=str(i),
                      month=month, week_of_month=week, brand_name=brand, model_name=f"M{i}",
                      sales_qty=qty, sales_amount=amount, corrected_sales_qty=30 if i == 1 else None,
                      corrected_sales_amount=300 if i == 1 else None))
    for i in (1, 1, 3):
        analytics.add(PublishedItemSpec(published_item_id=i, spec_name="室内屏幕", spec_value="带屏"))
    analytics.commit()

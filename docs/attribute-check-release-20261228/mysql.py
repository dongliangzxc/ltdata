"""Migration and workflow checks in disposable MySQL on a network with no routes out."""
import subprocess
from sqlalchemy import inspect, text
from app.models.database import Base, SessionLocal, engine
from app.models import schemas as s
from app.services import attribute_checks as checks
from app.services.matcher import run_match
from app.api.match_api import edit_task_item, task_edit_preview

assert engine.url.database == "check_qa" and engine.url.host.startswith("attribute-check-db-")
def alembic(*args):
    subprocess.run(["alembic", *args], check=True)
Base.metadata.create_all(engine)
alembic("stamp", "attribute_checks_20261228")
alembic("downgrade", "export_downloads_20261224")
assert not inspect(engine).has_table("attribute_checks")
with engine.begin() as c:
    c.execute(text("INSERT INTO match_results(id,raw_data_id,clean_job_id,match_status,is_disabled) VALUES(50,99,99,'matched',0)"))
alembic("upgrade", "head")
assert inspect(engine).has_table("attribute_checks")
with SessionLocal() as db:
    row=db.get(s.MatchResult,50)
    assert row.match_status=="matched" and row.task_specs is None and row.prev_task_specs is None
    cat="smart_lock"
    user=s.User(username="qa",is_admin=1,is_active=1,hashed_password="no-login",permissions=["processing_workbench"])
    model=s.ModelRecord(category_code=cat,brand_code="QA",model_code="LOCK-A",status="active")
    upload=s.UploadFileRecord(filename="qa.csv",platform="jd",status="done")
    db.add_all([user,model,upload,s.Category(code=cat,name="智能门锁")])
    db.flush()
    spec={"静脉":"掌静脉","指静脉开锁":"支持","掌静脉开锁":"不支持"}
    for k,v in spec.items():
        db.add(s.MetadataSpec(category_code=cat,spec_name=k,spec_type="text",required=1))
        db.add(s.ModelSpec(model_id=model.id,spec_name=k,spec_value=v))
    needs={"指静脉开锁":"不支持","掌静脉开锁":"支持"}
    db.add(s.AttributeCheck(category_code=cat,name="测试规则",condition_field="静脉",condition_value="掌静脉",requirements=needs))
    jobs=[]
    for month in (202612,202701):
        task=s.CleanJobRecord(status="reviewing",category_code=cat,platform="jd",file_ids=[upload.id])
        fields=dict(platform="jd",country_code="CN",item_id="123",item_name="智能门锁",item_url="https://item.jd.com/123.html",month=month)
        raw=s.RawDataRecord(file_id=upload.id,**fields)
        db.add_all([task,raw])
        db.flush()
        db.add(s.CleanedDataRecord(clean_job_id=task.id,raw_data_id=raw.id,**fields))
        jobs.append(task)
        if month==202612:
            current=s.MatchResult(raw_data_id=raw.id,clean_job_id=task.id,model_id=model.id,match_status="matched")
            db.add(current)
    db.commit()
    assert db.query(s.MatchResult).filter(checks.check_filter(db,jobs[0])).count()==1
    preview=task_edit_preview(current.id,model.id,db,user)
    result=edit_task_item(current.id,checks.TaskEdit(model_id=model.id,version=preview["version"],specs=needs),db,user)
    assert not result["check_errors"] and db.query(s.MatchResult).filter(checks.check_filter(db,jobs[0])).count()==0
    run_match(db,jobs[1].id)
    inherited=db.query(s.MatchResult).filter_by(clean_job_id=jobs[1].id).one()
    assert inherited.match_source=="previous_edit" and inherited.task_specs==needs
    assert not db.query(s.ItemUrlMapping).count() and not db.query(s.HistoricalMapping).count()
    assert db.query(s.ModelSpec).filter_by(spec_name="指静脉开锁").one().spec_value=="支持"
print("MYSQL_OK migrations, old row preserved, checks, item edit, January reuse, unchanged shared data")

"""Reproduce the warm-process stale-rule defect on baseline; prove fixed candidate."""
import os,sys,tempfile,json
from pathlib import Path
backend=Path(sys.argv[1]);runtime=Path(tempfile.mkdtemp(prefix='sales-cache-proof-'))
os.environ.update(DATABASE_URL=f'sqlite:///{runtime}/main.db',ANALYTICS_DATABASE_URL=f'sqlite:///{runtime}/analytics.db',LLM_ENABLED='false',TRANSLATION_ENABLED='false',OPENCODE_API_KEY='')
sys.path.insert(0,str(backend))
from app.models.database import engine,SessionLocal
from app.models.schemas import InterventionRule
from app.services.data_cleaner import _load_intervention_rules
from app.services import rawdata_cache
rawdata_cache._enabled=True
InterventionRule.__table__.create(engine)
with SessionLocal() as db:assert _load_intervention_rules(db,'paper')==[]
with SessionLocal() as db:
    db.add(InterventionRule(name='跨进程零销量',category_code='paper',action='filter',conditions={'sales_qty':{'op':'eq','value':0}}));db.commit()
with SessionLocal() as db:visible=_load_intervention_rules(db,'paper')
stale=not visible
assert stale==(sys.argv[2]=='stale')
print(json.dumps({'expected':sys.argv[2],'staleRuleReproduced':stale,'visibleRules':len(visible),'database':'disposable SQLite','passed':True},ensure_ascii=False))

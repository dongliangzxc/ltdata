"""Preserve the actual worker base; transplant only monthly mapping changes."""
from pathlib import Path
import sys,shutil,json,hashlib
live=Path(sys.argv[1]);source=Path(sys.argv[2])
for n in ['services/matcher.py','services/url_mapping_enablement.py','services/url_mapping_periods.py','services/url_mapping_importer.py','services/batch_review_confirm.py','services/model_db_importer.py','api/url_mapping_api.py']:
 p=live/'app'/n;p.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(source/'app'/n,p)
p=live/'app/models/schemas.py';s=p.read_text();assert 'data_period = Column' not in s
s=s.replace('Enum, Index','Enum, Index, Computed').replace('UniqueConstraint("platform", "item_id", name="uq_platform_item")','UniqueConstraint("platform", "item_id", "data_period", name="uq_platform_item_period")').replace('    data_year  = Column(SmallInteger, nullable=True,','    data_period = Column(Integer, Computed("coalesce(data_year, 0) * 100 + coalesce(data_month, 0)", persisted=False))\n    data_year  = Column(SmallInteger, nullable=True,',1);p.write_text(s)
for n,fn in [('clean.py','_upsert_url_mapping_from_match'),('match_api.py','_upsert_url_mapping_for_raw')]:
 p=live/'app/api'/n;s=p.read_text();original=(source/'app/api'/n).read_text();a=original.index('def '+fn+'(');b=original.index('\n\ndef ',a+5);start=s.index('def '+fn+'(');end=s.index('\n\ndef ',start+5);s=s[:start]+original[a:b]+s[end:]
 s='from app.services.url_mapping_periods import write_confirmed_mapping\n'+s;p.write_text(s)
shutil.copy2(source/'alembic/versions/p92a1b2c3d4e5_mapping_month_versions.py',live/'alembic/versions/p92a1b2c3d4e5_mapping_month_versions.py')
actual={str(p.relative_to(live)):hashlib.sha256(p.read_bytes()).hexdigest() for p in (live/'app').rglob('*.py')}
if len(sys.argv)>3:assert actual==json.loads(Path(sys.argv[3]).read_text()),'Worker source mismatch'
print(json.dumps(actual))

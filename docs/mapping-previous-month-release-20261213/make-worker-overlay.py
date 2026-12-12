"""Deterministic build transform, verified locally against the worker candidate."""
from pathlib import Path
import sys,shutil,json,hashlib
live=Path(sys.argv[1]);source=Path(sys.argv[2]);manifest=json.loads(Path(sys.argv[3]).read_text())
for name in ['services/matcher.py','services/url_mapping_enablement.py','api/url_mapping_api.py']:
 dst=live/'app'/name;dst.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(source/'app'/name,dst)
p=live/'app/models/schemas.py';s=p.read_text();assert 'enablement_auto' not in s
s=s.replace('    data_year  = Column(SmallInteger, nullable=True,','    enablement_auto = Column(SmallInteger, nullable=False, default=1, server_default="1", comment="按处理月份自动启用上月链接")\n    data_year  = Column(SmallInteger, nullable=True,',1).replace('    is_enabled:    bool = True','    is_enabled:    bool = True\n    enablement_auto: bool = True');p.write_text(s)
for name,func in [('clean.py','_upsert_url_mapping_from_match'),('match_api.py','_upsert_url_mapping_for_raw')]:
 p=live/'app/api'/name;s=p.read_text();original=(source/'app/api'/name).read_text();a=original.index('def '+func+'(');b=original.index('\n\ndef ',a+5);start=s.index('def '+func+'(');end=s.index('\n\ndef ',start+5);s=s[:start]+original[a:b]+s[end:]
 marker='from app.services.matcher import ' if 'from app.services.matcher import ' in s else 'from app.models.schemas import ';s=s.replace(marker,'from app.services.url_mapping_enablement import confirmation_period\n'+marker,1);p.write_text(s)
for name in ['p88a1b2c3d4e5_metadata_sort_order.py','p89a1b2c3d4e5_monthly_exchange_rates.py','p91a1b2c3d4e5_mapping_previous_month.py']:shutil.copy2(source/'alembic/versions'/name,live/'alembic/versions'/name)
actual={str(p.relative_to(live)):hashlib.sha256(p.read_bytes()).hexdigest() for p in (live/'app').rglob('*.py')}
assert actual==manifest,'Worker build differs from the exact locally tested source'
print('Worker overlay verified:',len(actual),'modules')

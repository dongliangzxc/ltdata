from pathlib import Path
import hashlib
p=Path('/app/app/api/clean.py')
assert hashlib.sha256(p.read_bytes()).hexdigest()=='5123095c10ebb30de0475cb17280a0525c6b7d0df61f556832b1c0a993c70a32','Worker base drift'
s=p.read_text()
for old,new in [
 ('job.row_filtered = db.query(FilteredItem).filter_by(clean_job_id=job.id).count()','job.row_filtered = db.query(FilteredItem).filter_by(clean_job_id=job.id, is_recovered=0).count()'),
 ('filtered_count = db.query(FilteredItem).filter(FilteredItem.clean_job_id == job.id).count()','filtered_count = db.query(FilteredItem).filter_by(clean_job_id=job.id, is_recovered=0).count()')]:
 assert s.count(old)==1,old
 s=s.replace(old,new)
p.write_text(s)
assert hashlib.sha256(p.read_bytes()).hexdigest()=='d93a2e9771d93479ffb01a267aed7960356177ccc6670c8bd5a27d933dc66350','Worker candidate drift'

"""Inspect the concurrent schema-only drift without accepting changes to affected classes."""
import ast,hashlib,json,os,tempfile
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];OUT=Path(os.environ.get('QA_OUTPUT_DIR',ROOT/'outputs/clean-create-model-default-specs-20261212'));manifest=json.loads((OUT/'final-backend-source-manifest.json').read_text());expected=manifest['app/models/schemas.py']
old=next(p for p in Path(tempfile.gettempdir()).glob('luotu-default-specs-final-*/backend/app/models/schemas.py') if hashlib.sha256(p.read_bytes()).hexdigest()==expected)
current=ROOT/'backend/app/models/schemas.py'
def classes(path):return {n.name:ast.dump(n,include_attributes=False) for n in ast.parse(path.read_text()).body if isinstance(n,ast.ClassDef)}
a,b=classes(old),classes(current);changed=[name for name in sorted(set(a)|set(b)) if a.get(name)!=b.get(name)]
affected=['User','Category','CategoryExtraField','BrandRecord','BrandCategory','ModelRecord','ModelSpec','MetadataSpec','RawDataRecord','MatchResult','MatchResultCandidate','MatchResultAttr','ItemUrlMapping','CleanJobRecord','CleanJobItemRecord','CleanedDataRecord','FilteredItem','InterventionRule','ModelReviewBatch','Country']
assert all(name in a and name in b for name in affected)
impacted=sorted(set(changed)&set(affected));result={'changedClasses':changed,'affectedClassesCompared':affected,'changedAffectedClasses':impacted,'currentSchemaHash':hashlib.sha256(current.read_bytes()).hexdigest(),'testedSchemaHash':expected}
(OUT/'schema-scope.json').write_text(json.dumps(result,ensure_ascii=False,indent=2));print(json.dumps(result,ensure_ascii=False,indent=2));assert not impacted

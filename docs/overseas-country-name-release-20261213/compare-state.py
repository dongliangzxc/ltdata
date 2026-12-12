"""Compare declared read-only production samples; not a full database checksum."""
import json,sys
from pathlib import Path
before,after=map(lambda p:json.loads(Path(p).read_text()),sys.argv[1:3])
keys=['revision','runtime_hashes','tables','active_ids','required_specs','target_statuses','staged_statuses','countries','spec_order']
diff=[key for key in keys if before.get(key)!=after.get(key)]
result={'compared':keys,'differences':diff,'same':not diff,'fullDatabaseComparison':False}
Path(sys.argv[3]).write_text(json.dumps(result,ensure_ascii=False,indent=2));print(json.dumps(result,ensure_ascii=False));assert not diff,diff

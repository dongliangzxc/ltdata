"""Inspect only the disposable database created by server.py."""
import os
import json
import sqlite3
from pathlib import Path

out = Path(os.environ.get("QA_OUTPUT_DIR", str(Path(__file__).resolve().parents[2] / "outputs/clean-create-model-default-specs-20261212")))
info = json.loads((out / "environment.json").read_text())
runtime = Path(info["runtime"])
assert runtime.name.startswith("luotu-model-review-")
with sqlite3.connect(f"file:{runtime / 'main.db'}?mode=ro", uri=True) as db:
    db.row_factory = sqlite3.Row
    result = {
        "counts": {table: db.execute(f"SELECT count(*) FROM {table}").fetchone()[0]
                   for table in ["models", "model_specs", "metadata_specs", "match_results", "raw_data", "clean_jobs"]},
        "metadata": [dict(row) for row in db.execute("SELECT category_code,spec_name,required FROM metadata_specs ORDER BY category_code,spec_name")],
        "matches": [dict(row) for row in db.execute("SELECT id,model_id,match_status FROM match_results ORDER BY id")],
        "created_specs": [dict(row) for row in db.execute("SELECT m.model_code,m.category_code,s.spec_name,s.spec_value FROM models m LEFT JOIN model_specs s ON s.model_id=m.id WHERE m.model_code LIKE 'QA-%' ORDER BY m.model_code,s.spec_name")],
    }
print(json.dumps(result, ensure_ascii=False, indent=2))

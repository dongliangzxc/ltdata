"""Run the existing isolated harness plus the affected brand-row and intersection tests."""
from pathlib import Path
import sys
root = Path(__file__).resolve().parents[2]
harness = root/'docs/review-sales-20261220/run-tests.py'
code = harness.read_text()
assert 'import pytest\n' in code
code = code.replace('import pytest\n', '''files.append("test_review_fields.py")
files += ["test_clean_api.py::"+name for name in (
    "test_brand_rows_list_and_update", "test_brand_rows_allows_manual_override_for_text_only",
    "test_brand_rows_exclude_search_sort", "test_brand_rows_search_brand_code_by_brand_name")]
if "--new" in sys.argv:
    files = files[-5:]
if "--legacy" in sys.argv:
    files = ["test_review_multi_search.py", "test_white_label.py"]
import pytest
''')
exec(compile(code, str(harness), 'exec'))

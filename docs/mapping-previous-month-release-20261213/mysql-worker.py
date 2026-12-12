"""Instrument only raw cache loads, then run the actual unmodified worker main."""
from app.services import matcher,rawdata_cache
original=matcher._load_url_mapping_rows
count=0
def load(*args):
 global count
 count+=1
 print('QA_URL_RAW_CACHE_LOAD',count,flush=True)
 return original(*args)
matcher._load_url_mapping_rows=load
print('QA_WORKER_CACHE_ENABLED',rawdata_cache._enabled,flush=True)
from app.workers.clean_worker import main
main()

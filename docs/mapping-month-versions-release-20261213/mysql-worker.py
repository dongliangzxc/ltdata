from app.services import rawdata_cache,matcher
print('QA_CONTEXT_CACHE_ENABLED',rawdata_cache._enabled,flush=True)
original=matcher._load_url_mapping_rows
count=0
def load(*args):
 global count
 count+=1;print('QA_URL_MONTH_READ',count,flush=True);return original(*args)
matcher._load_url_mapping_rows=load
from app.workers.clean_worker import main
main()

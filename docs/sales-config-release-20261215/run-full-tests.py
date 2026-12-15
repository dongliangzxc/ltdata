"""Fresh disposable DB/directories per run; no production connection or password changes."""
import os,sys,tempfile,shlex
from pathlib import Path
root=Path(__file__).resolve().parents[2]
backend=Path(sys.argv[1]).resolve() if len(sys.argv)>1 else root/'backend'
runtime=Path(tempfile.mkdtemp(prefix='luotu-ds41-tests-'))
os.environ.update(DATABASE_URL=f'sqlite:///{runtime}/main.db',ANALYTICS_DATABASE_URL=f'sqlite:///{runtime}/analytics.db',UPLOAD_DIR=str(runtime/'uploads'),EXPORT_DIR=str(runtime/'exports'),CLEAN_BACKGROUND_ENABLED='false',LLM_ENABLED='false',OPENCODE_API_KEY='')
sys.path.insert(0,str(backend))
os.chdir(backend)
from app.models.database import Base,engine
from app.models import schemas
Base.metadata.create_all(engine)
import pytest
if os.environ.get('QA_TEST_SELECTION'):
    sys.exit(pytest.main(shlex.split(os.environ['QA_TEST_SELECTION'])+['-q','--tb=short','-W','ignore::DeprecationWarning','--junitxml='+str(Path(sys.argv[2]).resolve())]))
sys.exit(pytest.main(['tests/','-q','--tb=short','-W','ignore::DeprecationWarning','--junitxml='+str(Path(sys.argv[2]).resolve())] if len(sys.argv)>2 else ['tests/','-q','--tb=short','-W','ignore::DeprecationWarning']))

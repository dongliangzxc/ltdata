"""Run the complete suite with isolated globals; optionally load pre-fix exporter."""
import os,sys,tempfile,subprocess
from pathlib import Path
root=Path(__file__).resolve().parents[2]
out=root/'outputs/clean-export-specs-20261215'; runtime=Path(tempfile.mkdtemp(prefix='luotu-export-tests-'))
os.environ.update(DATABASE_URL=f'sqlite:///{runtime}/main.db',ANALYTICS_DATABASE_URL=f'sqlite:///{runtime}/analytics.db',UPLOAD_DIR=str(runtime/'uploads'),EXPORT_DIR=str(runtime/'exports'),TRANSLATION_ENABLED='false',LLM_ENABLED='false',OPENCODE_API_KEY='')
os.chdir(root/'backend');sys.path.insert(0,str(root/'backend'))
if '--baseline' in sys.argv:
 import importlib.util
 p=out/'exporter-before.py'; spec=importlib.util.spec_from_file_location('app.services.exporter',p); mod=importlib.util.module_from_spec(spec);sys.modules['app.services.exporter']=mod;spec.loader.exec_module(mod)
 import app.services
 app.services.exporter=mod
import pytest
raise SystemExit(pytest.main(['tests/','-q','--tb=short','--junitxml='+str(out/('baseline-full.xml' if '--baseline' in sys.argv else 'backend-full.xml'))]))

import os,json,hashlib,subprocess
from pathlib import Path
out=Path(os.environ["O"])
def files(folder):return {str(p.relative_to(folder)):hashlib.sha256(p.read_bytes()).hexdigest() for p in folder.rglob("*") if p.is_file()}
def save(name,data):(out/name).write_text(json.dumps(data,indent=2,ensure_ascii=False))
if not (out/"tested.json").exists():
    changes=subprocess.check_output(["git","-c","core.quotePath=false","diff","--name-only",(out/"base.txt").read_text().strip()]).decode().splitlines()
    changes += subprocess.check_output(["git","-c","core.quotePath=false","ls-files","--others","--exclude-standard"]).decode().splitlines()
    changes=[n for n in changes if n not in ("frontend/node_modules","backend/.venv") and not n.startswith("docs/attribute-check-release-")]
    assert all(Path(n).is_file() and not Path(n).is_symlink() for n in changes)
    save("tested.json",{n:hashlib.sha256(Path(n).read_bytes()).hexdigest() for n in sorted(changes)})
if (out/'dist/index.html').exists() and not (out/'build-digests.json').exists():
    save("build-digests.json",files(out/"dist"))

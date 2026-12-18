set -eu
cd "$(dirname "$0")"
export PYTHONPATH=/private/tmp/luotu-playwright-py312-20261217
export PLAYWRIGHT_BROWSERS_PATH=/private/tmp/luotu-playwright-browsers-20261217
python=../../backend/.venv/bin/python
"$python" server.py >server.log 2>&1 &
pid=$!
trap 'kill "$pid" 2>/dev/null || true' EXIT
for i in $(seq 1 100); do
    if grep -q 'Uvicorn running' server.log; then break; fi
    if ! kill -0 "$pid"; then cat server.log; exit 1; fi
    sleep 0.2
done
"$python" -u browser.py > browser.log 2>&1 || { tail -40 browser.log; tail -10 server.log; exit 1; }
cat browser.log

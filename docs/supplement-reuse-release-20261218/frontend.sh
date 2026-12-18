set -eu
D=$(cd "$(dirname "$0")" && pwd)
cd "$D/../../frontend"
node scripts/sync-manual.mjs --check
node node_modules/vite/bin/vite.js build --outDir "$D/dist" --emptyOutDir > "$D/build.log" 2>&1
node node_modules/typescript/bin/tsc --noEmit > "$D/typescript.log" 2>&1 && echo "tsc --noEmit exit 0" >> "$D/typescript.log" || { cat "$D/typescript.log"; exit 1; }
find src -name '*.test.cjs' | sort | while read -r f; do
  if node "$f" >> "$D/frontend.log" 2>&1; then echo "PASS $f"; else echo "FAIL $f"; fi
done > "$D/frontend-results.log"
grep -c '^PASS' "$D/frontend-results.log"
if grep "^FAIL" "$D/frontend-results.log"; then exit 1; fi

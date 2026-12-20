#!/bin/bash
set -eu
cd "$(dirname "$0")/../.."
out="${QA_OUTPUT_DIR:-$PWD/outputs/model-brand-category-20261220}"
mkdir -p "$out"
node frontend/scripts/sync-manual.mjs --check > "$out/manual.log"
shasum -a 256 frontend/src/components/CreateModelModal.tsx frontend/src/utils/brandOptions.ts frontend/src/pages/Manual/content.json docs/使用手册.md > "$out/built.sha256"
cd frontend
node node_modules/typescript/bin/tsc --noEmit > "$out/typecheck.log" 2>&1
echo 'tsc --noEmit passed' >> "$out/typecheck.log"
node node_modules/vite/bin/vite.js build --outDir "$out/dist" > "$out/build.log" 2>&1

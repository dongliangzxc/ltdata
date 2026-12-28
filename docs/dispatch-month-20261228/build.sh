#!/bin/bash
# Freeze UI sources and the manual together so parallel edits cannot change the expected download.
set -eu
cd "$(dirname "$0")/../.."
out="$PWD/outputs/dispatch-month-20261228"
mkdir -p "$out"
tmp=$(mktemp -d)
mkdir -p "$tmp/frontend" "$tmp/docs"
cp -R frontend/src frontend/scripts frontend/index.html frontend/package.json frontend/vite.config.ts frontend/tsconfig*.json "$tmp/frontend/"
ln -s "$PWD/frontend/node_modules" "$tmp/frontend/node_modules"
cp docs/使用手册.md docs/快手数据操作指南.md "$tmp/docs/"
cd "$tmp"
node frontend/scripts/sync-manual.mjs --check > "$out/manual.log"
cp docs/使用手册.md "$out/使用手册.md"
cp frontend/src/pages/Manual/content.json "$out/content.json"
cd frontend
node node_modules/vite/bin/vite.js build --outDir "$out/frontend-dist" > "$out/build.log" 2>&1

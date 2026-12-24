#!/bin/bash
cd "$(dirname "$0")/../../frontend" || exit 1
failed=0
while read -r file; do
  if node "$file"; then echo "PASS $file"; else echo "FAIL $file"; failed=1; fi
done < <(find src -name '*.test.cjs' | sort)
exit "$failed"

# Review search-count release, 2026-12-13

Base: production 467cdad. Scope: filtered summary invalidation, cache scope isolation, corresponding manual and tests. Existing autosave and default model attributes are preserved. API, worker, permissions, database and migrations are unchanged.

Run full runtime-backend tests and compare all known failures; new failures block release. Run frontend suite, typecheck/build and isolated real-browser/SQL checks. Commit and push locally, then server pulls the exact revision. Deploy only frontend; verify source/asset hashes and keep rollback. Production browser is read-only (GET/HEAD/OPTIONS), with no token, HAR or trace persistence. QA_RELEASE_DIR selects evidence output. QA_BACKEND_ROOT selects a hash-verified runtime copy for isolated checks.

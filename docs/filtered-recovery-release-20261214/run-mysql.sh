#!/bin/bash
set -euo pipefail
name=luotu-filtered-recovery-qa-20261214
root=$(mktemp -d /tmp/luotu-filtered-recovery-mysql-20261214.XXXXXX)
mkdir -p "$root"
tar -xzf /tmp/luotu-filtered-recovery-mysql-bundle.tar.gz -C "$root"
docker network create "$name" >/dev/null
cleanup(){ docker rm -f "$name-db" >/dev/null 2>&1 || true; docker network rm "$name" >/dev/null 2>&1 || true; }
trap cleanup EXIT
docker run -d --name "$name-db" --network "$name" --network-alias mysql --memory 512m --cpus 1 --pids-limit 256 --tmpfs /var/lib/mysql:rw,size=512m -e MYSQL_ROOT_PASSWORD=DisposableRecoveryQA123 -e MYSQL_ROOT_HOST=% -e MYSQL_DATABASE=qa_main mysql:8.0.36 --innodb-buffer-pool-size=64M --performance-schema=OFF --max-connections=30 >/dev/null
ready=0
for i in $(seq 1 60); do
 if docker exec "$name-db" sh -c 'MYSQL_PWD="$MYSQL_ROOT_PASSWORD" mysql -uroot -e "SELECT 1"' >/dev/null 2>&1; then ready=1; break; fi
 sleep 1
done
test "$ready" -eq 1
docker exec "$name-db" sh -c 'MYSQL_PWD="$MYSQL_ROOT_PASSWORD" mysql -uroot -e "ALTER DATABASE qa_main CHARACTER SET utf8mb4; CREATE DATABASE qa_analytics CHARACTER SET utf8mb4;"'
docker run --rm --network "$name" --memory 768m --cpus 1 --pids-limit 256 --entrypoint python -e PYTHONPATH=/app -e DATABASE_URL=mysql+pymysql://root:DisposableRecoveryQA123@mysql/qa_main -e ANALYTICS_DATABASE_URL=mysql+pymysql://root:DisposableRecoveryQA123@mysql/qa_analytics -e LLM_ENABLED=false -e TRANSLATION_ENABLED=false -e CLEAN_BACKGROUND_ENABLED=false -e SECRET_KEY=disposable-qa-signing-only -e UPLOAD_DIR=/tmp/qa-uploads -e EXPORT_DIR=/tmp/qa-exports -v "$root/app:/app/app:ro" -v "$root/mysql-check.py:/qa/mysql-check.py:ro" sha256:40166b498ed2beab2e5f18778a556a5649e9a4abf58d5d7db0b7336dac3b4e73 /qa/mysql-check.py

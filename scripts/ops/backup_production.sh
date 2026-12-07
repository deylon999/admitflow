#!/usr/bin/env bash
# Consistent PostgreSQL dump plus the raw store, verified by restoring into a throwaway database.
# Usage: scripts/backup_production.sh <output-dir>
# Env: COMPOSE (default "docker compose -f compose.prod.yaml"), RAW_SERVICE (default worker),
#      KEEP_DAYS (default 14). The copies are not encrypted: keep the directory private.
set -euo pipefail
umask 077
output=${1:?output directory is required}
compose=${COMPOSE:-docker compose -f compose.prod.yaml}
raw_service=${RAW_SERVICE:-worker}
keep_days=${KEEP_DAYS:-14}
[[ "$keep_days" =~ ^[0-9]+$ ]] || { echo "KEEP_DAYS must be a nonnegative integer" >&2; exit 2; }
stamp=$(date -u +%Y%m%dT%H%M%SZ)
mkdir -p "$output"
output=$(cd -- "$output" && pwd -P)
target=$(mktemp -d "$output/.creating-$stamp.XXXXXXXX")
suffix=${target##*.}
check="admitflow_restore_$$_$suffix"
check_created=false
cleanup() {
  if [[ "$check_created" == true ]]; then
    $compose exec -T db dropdb -U admitflow "$check" || true
  fi
}
trap cleanup EXIT

$compose exec -T db pg_dump -Fc -U admitflow admitflow > "$target/db.dump"
$compose exec -T "$raw_service" tar -C /app/var -cf - raw > "$target/raw.tar"
tar -tf "$target/raw.tar" > /dev/null

count_rows='SELECT table_name, (xpath($$/row/c/text()$$, query_to_xml(format($$SELECT count(*) AS c FROM %I$$, table_name), false, true, $$$$)))[1]::text FROM information_schema.tables WHERE table_schema = $$public$$ ORDER BY 1'
$compose exec -T db psql -qAt -U admitflow -d admitflow -c "$count_rows" > "$target/source-counts.txt"
$compose exec -T db createdb -U admitflow "$check"
check_created=true
$compose exec -T db pg_restore --no-owner --single-transaction --exit-on-error -U admitflow -d "$check" < "$target/db.dump"
$compose exec -T db psql -qAt -U admitflow -d "$check" -c "$count_rows" > "$target/restored-counts.txt"
if ! diff -q "$target/source-counts.txt" "$target/restored-counts.txt" > /dev/null; then
  echo "backup_verification_failed: row counts differ" >&2
  exit 1
fi
$compose exec -T db psql -qAt -U admitflow -d "$check" -c 'SELECT payload_hash FROM source_snapshots UNION SELECT original_sha256 FROM program_catalog_revisions' > "$target/raw-references.txt"
python3 "$(dirname -- "${BASH_SOURCE[0]}")/verify_raw_archive.py" "$target/raw.tar" "$target/raw-references.txt"
$compose exec -T db dropdb -U admitflow "$check"
check_created=false

touch "$target/.verified"
verified="$output/$stamp-$suffix"
mv -T -- "$target" "$verified"
while IFS= read -r -d '' old; do
  if [[ -f "$old/.verified" && ! -L "$old/.verified" ]]; then
    rm -rf -- "$old"
  fi
done < <(find "$output" -regextype posix-extended -mindepth 1 -maxdepth 1 -type d \
  -regex '.*/[0-9]{8}T[0-9]{6}Z-[A-Za-z0-9]{8}' -mtime "+$keep_days" -print0)
python3 -c 'import json, sys; print(json.dumps(dict(backup=sys.argv[1], verified=True, tables=int(sys.argv[2]))))' \
  "$verified" "$(wc -l < "$verified/source-counts.txt")"

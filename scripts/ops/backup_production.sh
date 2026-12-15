#!/usr/bin/env bash
# Consistent PostgreSQL dump plus the raw store, verified by restoring into a throwaway database.
# Usage: scripts/backup_production.sh <output-dir>
# Env: COMPOSE (default "docker compose -f compose.prod.yaml"), RAW_SERVICE (default worker),
#      KEEP_DAYS (default 14). The copies are not encrypted: keep the directory private.
set -euo pipefail
umask 077
output=${1:?output directory is required}
read -r -a compose <<< "${COMPOSE:-docker compose -f compose.prod.yaml}"
raw_service=${RAW_SERVICE:-worker}
keep_days=${KEEP_DAYS:-14}
if [[ ! $keep_days =~ ^[0-9]{1,5}$ || $output =~ [[:cntrl:]] ]]; then
  echo 'Invalid backup directory or KEEP_DAYS' >&2
  exit 1
fi

mkdir -p -- "$output"
if [[ -L $output || ! -d $output || $(stat -c '%a' -- "$output") != 700 ]]; then
  echo 'Backup destination must be a private directory with mode 0700' >&2
  exit 1
fi
output=$(cd -- "$output" && pwd -P)
stamp=$(date -u +%Y%m%dT%H%M%SZ)
stage=$(mktemp -d -- "$output/.admitflow-backup.XXXXXXXXXX")
suffix=${stage##*.}
target="$output/admitflow-$stamp-$suffix"
check="admitflow_verify_${suffix,,}"
created=false

db() {
  "${compose[@]}" exec -T db "$@"
}

cleanup() {
  local status=$?
  if $created && ! db dropdb -U admitflow "$check"; then
    status=1
  fi
  if [[ -n $stage ]] && ! rm -rf -- "$stage"; then
    status=1
  fi
  exit "$status"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

schema() {
  # PostgreSQL may emit random psql restricted-mode keys in plain-text dumps.
  db pg_dump -U admitflow --schema-only --no-owner "$1" |
    sed '/^\\restrict /d; /^\\unrestrict /d'
}

db pg_dump -Fc -U admitflow admitflow > "$stage/db.dump"
"${compose[@]}" exec -T "$raw_service" tar -C /app/var -cf - raw > "$stage/raw.tar"
tar -tf "$stage/raw.tar" > /dev/null

count_rows='SELECT table_name, (xpath($$/row/c/text()$$, query_to_xml(format($$SELECT count(*) AS c FROM %I$$, table_name), false, true, $$$$)))[1]::text FROM information_schema.tables WHERE table_schema = $$public$$ ORDER BY 1'
revision='SELECT version_num FROM public.alembic_version ORDER BY version_num'
db psql -X -v ON_ERROR_STOP=1 -qAt -U admitflow -d admitflow -c "$count_rows" > "$stage/source-counts.txt"
db psql -X -v ON_ERROR_STOP=1 -qAt -U admitflow -d admitflow -c "$revision" > "$stage/alembic.txt"
test -s "$stage/alembic.txt"
schema admitflow > "$stage/schema.sql"
db createdb --template=template0 -U admitflow "$check"
created=true
db pg_restore --single-transaction --exit-on-error --no-owner -U admitflow -d "$check" < "$stage/db.dump"
db psql -X -v ON_ERROR_STOP=1 -qAt -U admitflow -d "$check" -c "$count_rows" > "$stage/restored-counts.txt"
db psql -X -v ON_ERROR_STOP=1 -qAt -U admitflow -d "$check" -c "$revision" | cmp -s "$stage/alembic.txt" -
schema "$check" | cmp -s "$stage/schema.sql" -
db dropdb -U admitflow "$check"
created=false
if ! cmp -s "$stage/source-counts.txt" "$stage/restored-counts.txt"; then
  echo 'backup_verification_failed: row counts differ' >&2
  exit 1
fi

(
  cd -- "$stage"
  sha256sum db.dump raw.tar source-counts.txt restored-counts.txt schema.sql alembic.txt > SHA256SUMS
  sha256sum -c SHA256SUMS > /dev/null
  printf '%s\n' admitflow-postgres-raw-v1 > .admitflow-verified
)
mv -T -- "$stage" "$target"
stage=''

# Lock only retention; dump and restore can run concurrently.
(
  flock --exclusive 9
  for candidate in "$output"/admitflow-*; do
    [[ ${candidate##*/} =~ ^admitflow-[0-9]{8}T[0-9]{6}Z-[A-Za-z0-9]{10}$ ]] || continue
    [[ $candidate != "$target" && -d $candidate && ! -L $candidate ]] || continue
    marker="$candidate/.admitflow-verified"
    [[ -f $marker && ! -L $marker && -f $candidate/SHA256SUMS && ! -L $candidate/SHA256SUMS ]] || continue
    [[ $(< "$marker") == admitflow-postgres-raw-v1 ]] || continue
    if [[ -n $(find "$candidate" -maxdepth 0 -mtime "+$keep_days" -print) ]]; then
      rm -rf -- "$candidate"
    fi
  done
) 9< "$output"
json_target=${target//\\/\\\\}
json_target=${json_target//\"/\\\"}
printf '{"backup":"%s","verified":true,"tables":%d}\n' "$json_target" "$(wc -l < "$target/source-counts.txt")"

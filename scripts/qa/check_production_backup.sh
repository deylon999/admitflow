#!/usr/bin/env bash
# Run inside an isolated PostgreSQL container with POSTGRES_DB=admitflow.
set -euo pipefail
[[ ${KAN240_DISPOSABLE_BACKUP_TEST:-} == yes && ${POSTGRES_DB:-} == admitflow ]]
backup_script=${1:?pass the production backup script path}
sandbox=$(mktemp -d)
trap 'rm -rf -- "$sandbox"' EXIT

psql -X -v ON_ERROR_STOP=1 -U admitflow -d admitflow <<'SQL'
CREATE TABLE backup_parent (id integer PRIMARY KEY, label text NOT NULL);
CREATE TABLE backup_child (id integer PRIMARY KEY, parent_id integer REFERENCES backup_parent);
CREATE TABLE alembic_version (version_num varchar(32) PRIMARY KEY);
INSERT INTO backup_parent VALUES (1, 'synthetic');
INSERT INTO backup_child VALUES (2, 1);
INSERT INTO alembic_version VALUES ('0018');
SQL
createdb -U admitflow admitflow_restore_check
psql -X -v ON_ERROR_STOP=1 -U admitflow -d admitflow_restore_check -c 'CREATE TABLE sentinel (id integer)'

mkdir -p "$sandbox/raw" "$sandbox/backups/hold-for-audit"
chmod 700 "$sandbox/backups"
printf 'synthetic raw fixture' > "$sandbox/raw/object"
touch -t 200101010000 "$sandbox/backups/hold-for-audit"
cat > "$sandbox/compose" <<'SH'
#!/usr/bin/env bash
set -euo pipefail
[[ $1 == exec && $2 == -T ]]
service=$3
shift 3
if [[ $service == worker ]]; then
    [[ ${FAIL_RAW:-} != yes ]] || exit 1
    exec tar -C "$BACKUP_TEST_ROOT" -cf - raw
fi
[[ $service == db ]]
exec "$@"
SH

export BACKUP_TEST_ROOT=$sandbox COMPOSE="bash $sandbox/compose"
bash "$backup_script" "$sandbox/backups"
result=0
if [[ ! -d $sandbox/backups/hold-for-audit ]]; then
    echo 'Unrelated old directory was removed' >&2
    result=1
fi
if [[ $(psql -qAt -U admitflow -d admitflow_restore_check -c "SELECT to_regclass('public.sentinel')") != sentinel ]] ; then
    echo 'Existing verification database was replaced' >&2
    result=1
fi
(( result == 0 ))

backups=("$sandbox"/backups/admitflow-*)
[[ ${#backups[@]} == 1 && -d ${backups[0]} ]]
first=${backups[0]}
(cd "$first" && sha256sum -c SHA256SUMS > /dev/null)
tar -xOf "$first/raw.tar" raw/object | cmp - "$sandbox/raw/object"
[[ $(stat -c '%a' "$first") == 700 ]]
createdb -U admitflow restored_fixture
pg_restore --single-transaction --exit-on-error -U admitflow -d restored_fixture "$first/db.dump"
[[ $(psql -qAt -U admitflow -d restored_fixture -c 'SELECT version_num FROM alembic_version') == 0018 ]]
[[ $(psql -qAt -U admitflow -d restored_fixture -c 'SELECT label FROM backup_parent JOIN backup_child ON backup_parent.id = parent_id') == synthetic ]]
[[ $(psql -qAt -U admitflow -d restored_fixture -c "SELECT count(*) FROM pg_constraint WHERE contype = 'f'") == 1 ]]

touch -t 200101010000 "$first"
ln -s "$sandbox/backups/hold-for-audit" "$sandbox/backups/admitflow-20010101T000000Z-A123456789"
if FAIL_RAW=yes bash "$backup_script" "$sandbox/backups"; then
    echo 'Failed raw capture reported success' >&2
    exit 1
fi
[[ -d $first ]]
[[ -z $(find "$sandbox/backups" -maxdepth 1 -name '.admitflow-backup.*' -print) ]]

# Concurrent verification uses separately owned database and output names.
bash "$backup_script" "$sandbox/backups" &
first_pid=$!
bash "$backup_script" "$sandbox/backups" &
second_pid=$!
wait "$first_pid"
wait "$second_pid"
[[ ! -e $first && -d $sandbox/backups/hold-for-audit ]]
[[ -L $sandbox/backups/admitflow-20010101T000000Z-A123456789 ]]
[[ $(psql -qAt -U admitflow -d postgres -c "SELECT count(*) FROM pg_database WHERE datname LIKE 'admitflow_verify_%'") == 0 ]]
echo 'Production backup restore and retention verified.'

"""Exercise the operator backup command using a disposable PostgreSQL only."""
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import tempfile

from scripts.ops.postgres_runtime import disposable_postgres


def check():
    with tempfile.TemporaryDirectory() as directory, disposable_postgres() as database:
        root = Path(directory)
        raw = root / 'raw'
        raw.mkdir()
        content = b'synthetic raw fixture'
        digest = sha256(content).hexdigest()
        original = raw / digest
        original.write_bytes(content)

        database.command('createdb', '-U', 'admitflow', 'admitflow', check=True)
        database.command('createdb', '-U', 'admitflow', 'admitflow_restore_check', check=True)
        database.command('psql', '-X', '-v', 'ON_ERROR_STOP=1', '-U', 'admitflow', '-d', 'admitflow',
                         input=f"""
CREATE TABLE source_snapshots(payload_hash text PRIMARY KEY);
CREATE TABLE program_catalog_revisions(original_sha256 text REFERENCES source_snapshots);
INSERT INTO source_snapshots VALUES ('{digest}');
INSERT INTO program_catalog_revisions VALUES ('{digest}');
""", text=True, check=True)
        shim = root / 'compose'
        shim.write_text("""#!/usr/bin/env bash
set -euo pipefail
[[ $1 == exec && $2 == -T ]]
case $3 in
  db) exec docker exec -i "$BACKUP_TEST_CONTAINER" "${@:4}" ;;
  worker) exec tar -C "$BACKUP_TEST_ROOT" -cf - raw ;;
  *) exit 2 ;;
esac
""")
        shim.chmod(0o700)

        backups = root / 'backups'
        unrelated = backups / 'hold-for-audit'
        unrelated.mkdir(parents=True)
        old = backups / '20010101T000000Z-A1b2c3d4'
        old.mkdir()
        (old / '.verified').touch()
        os.utime(old, (978307200, 978307200))
        os.utime(unrelated, (978307200, 978307200))
        symlink = backups / '20010102T000000Z-A1b2c3d4'
        symlink.symlink_to(unrelated, target_is_directory=True)
        env = dict(os.environ, COMPOSE=str(shim), RAW_SERVICE='worker', KEEP_DAYS='1',
                   BACKUP_TEST_CONTAINER=database.name, BACKUP_TEST_ROOT=directory)
        command = ['bash', 'scripts/ops/backup_production.sh', str(backups)]

        original.write_bytes(b'corrupted')
        failed = subprocess.run(command, env=env, capture_output=True, text=True)
        assert failed.returncode != 0 and 'SHA-256 mismatch' in failed.stderr, failed.stderr
        assert old.is_dir(), 'Failure rotated a verified backup'
        assert sorted(p.parent for p in backups.glob('*/.verified')) == [old]

        original.write_bytes(content)
        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [pool.submit(subprocess.run, command, env=env, capture_output=True, text=True,
                                   check=True) for _ in range(2)]
            reports = [json.loads(future.result().stdout) for future in futures]
        published = {Path(report['backup']) for report in reports}
        assert len(published) == 2 and all(report['verified'] and report['tables'] == 2 for report in reports)
        for backup in published:
            assert backup.stat().st_mode & 0o777 == 0o700
            assert (backup / '.verified').is_file()
        assert not old.exists() and unrelated.is_dir() and symlink.is_symlink()
        remaining = database.command(
            'psql', '-XqAt', '-U', 'admitflow', '-d', 'postgres', '-c',
            "SELECT datname FROM pg_database WHERE datname LIKE 'admitflow_restore_%'",
            check=True, capture_output=True, text=True,
        )
        assert remaining.stdout.splitlines() == ['admitflow_restore_check']
        print('Verified concurrent restore, corrupt raw rejection, and scoped retention.')


if __name__ == '__main__':
    check()

import hashlib
import importlib.util
import io
from pathlib import Path
import tarfile

import pytest


path = Path(__file__).resolve().parents[2] / 'scripts/ops/verify_raw_archive.py'
spec = importlib.util.spec_from_file_location('verify_raw_archive', path)
archive = importlib.util.module_from_spec(spec)
spec.loader.exec_module(archive)


def write_tar(path, digest, body, *, symlink=False, duplicate=False):
    with tarfile.open(path, 'w') as stream:
        member = tarfile.TarInfo(f'raw/{digest}')
        if symlink:
            member.type = tarfile.SYMTYPE
            member.linkname = 'elsewhere'
            stream.addfile(member)
        else:
            member.size = len(body)
            stream.addfile(member, io.BytesIO(body))
            if duplicate:
                stream.addfile(member, io.BytesIO(body))


def test_backup_raw_verification_fails_closed_for_corrupt_missing_or_invalid_members(tmp_path):
    body = b'official original'
    digest = hashlib.sha256(body).hexdigest()
    path = tmp_path / 'raw.tar'
    write_tar(path, digest, body)
    archive.verify(path, [digest])
    with pytest.raises(ValueError, match='missing'):
        archive.verify(path, ['a' * 64])
    write_tar(path, digest, b'corrupt')
    with pytest.raises(ValueError, match='SHA-256 mismatch'):
        archive.verify(path, [digest])
    for shape in ('symlink', 'duplicate'):
        write_tar(path, digest, body, **{shape: True})
        with pytest.raises(ValueError, match='duplicate or invalid raw member'):
            archive.verify(path, [digest])

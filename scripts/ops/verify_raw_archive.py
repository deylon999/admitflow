"""Verify every content-addressed file referenced by a restored backup."""

import hashlib
from pathlib import Path
import re
import sys
import tarfile


def verify(archive, references):
    expected = set(references)
    if any(not re.fullmatch(r'[0-9a-f]{64}', digest) for digest in expected):
        raise ValueError('invalid raw reference')
    seen = set()
    with tarfile.open(archive, 'r|*') as store:
        for member in store:
            name = member.name.removeprefix('./')
            root, _, digest = name.partition('/')
            if root != 'raw' or digest not in expected:
                continue
            if digest in seen or not member.isfile():
                raise ValueError('duplicate or invalid raw member')
            source = store.extractfile(member)
            if source is None or hashlib.file_digest(source, 'sha256').hexdigest() != digest:
                raise ValueError('raw member SHA-256 mismatch')
            seen.add(digest)
    if expected != seen:
        raise ValueError(f'{len(expected - seen)} referenced raw files missing')


def main():
    try:
        verify(sys.argv[1], Path(sys.argv[2]).read_text(encoding='ascii').splitlines())
    except (OSError, ValueError, tarfile.TarError) as error:
        print(f'backup_verification_failed: {error}', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())

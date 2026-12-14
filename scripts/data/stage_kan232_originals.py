"""Stage exact KAN-232 cutoff documents from the reviewed source commit."""

from hashlib import sha256
from pathlib import Path
import re
import subprocess


ROOT = Path(__file__).resolve().parents[2]
SOURCE_COMMIT = '76c7d4c5e47a14d8857a65614106edd171cfacb6'
ORIGINAL_PATTERN = re.compile(
    r'ml/data/(?:hse-cutoffs|nstu-cutoffs|omgpu-cutoffs|rudn-cutoffs|kbsu-cutoffs/originals)'
    r'/([a-f0-9]{64})\.(?:html|pdf)'
)


def git(*args):
    return subprocess.check_output(['git', *args], cwd=ROOT)


def stage_originals():
    paths = git('ls-tree', '-r', '-z', '--name-only', SOURCE_COMMIT, '--', 'ml/data').decode().split('\0')
    names = [(path, match[1]) for path in paths if (match := ORIGINAL_PATTERN.fullmatch(path))]
    if not names:
        raise ValueError(f'No cutoff originals in {SOURCE_COMMIT}')
    for path, digest in names:
        destination = ROOT / path
        if destination.is_symlink():
            raise ValueError(f'Original path is a symbolic link: {path}')
        if destination.is_file():
            if sha256(destination.read_bytes()).hexdigest() != digest:
                raise ValueError(f'Existing original has a different SHA-256: {path}')
            continue
        body = git('show', f'{SOURCE_COMMIT}:{path}')
        if sha256(body).hexdigest() != digest:
            raise ValueError(f'Source commit original has a different SHA-256: {path}')
        destination.parent.mkdir(parents=True, exist_ok=True)
        with destination.open('xb') as original:
            original.write(body)
    return len(names)


if __name__ == '__main__':
    print(f'Verified {stage_originals()} cutoff originals from {SOURCE_COMMIT}')

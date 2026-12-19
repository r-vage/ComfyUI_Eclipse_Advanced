"""Select byte-identical timeline inputs or reserve a new filename."""

import os
import re
import stat
import threading
from pathlib import Path
from typing import BinaryIO

_BLOCK = 256 * 1024
_UPLOAD_LOCK = threading.Lock()


def valid_upload_name(name: str) -> bool:
    return bool(name and not os.path.splitdrive(name)[0] and not any(c in name for c in ("/", "\\", "\0", "..")))


def _candidates(root: Path, filename: str):
    # A browser drop carries only the basename. Prefer the original name,
    # including in nested folders, before considering numbered uploads.
    yield root / filename
    stem, suffix = os.path.splitext(filename)
    numbered = re.compile(re.escape(stem) + r" \([1-9][0-9]*\)" + re.escape(suffix))
    copies = []
    for folder, subdirs, files in os.walk(root, followlinks=False):
        subdirs[:] = sorted(name for name in subdirs if "\\" not in name)
        directory = Path(folder)
        if directory == root:
            copies = [name for name in files if numbered.fullmatch(name)]
        elif filename in files:
            yield directory / filename
    for name in sorted(copies, key=lambda value: (len(value), value)):
        yield root / name


def _matches(path: Path, source: BinaryIO, size: int) -> bool:
    try:
        info = path.lstat()
        if not stat.S_ISREG(info.st_mode) or info.st_size != size or path.resolve(strict=True) != path:
            return False
        flags = getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
        with open(path, "rb", opener=lambda name, mode: os.open(name, mode | flags)) as existing:
            if not os.path.samestat(info, os.fstat(existing.fileno())):
                return False
            source.seek(0)
            for offset in range(0, size, _BLOCK):
                length = min(_BLOCK, size - offset)
                chunk = source.read(length)
                if len(chunk) != length or chunk != existing.read(length):
                    return False
            current = path.lstat()
            return (os.path.samestat(info, current) and info.st_mtime_ns == current.st_mtime_ns
                    and current.st_size == size and not existing.read(1))
    except (OSError, RuntimeError):
        return False


def _write_new(root: Path, filename: str, source: BinaryIO, size: int) -> str:
    source.seek(0)
    stem, suffix = os.path.splitext(filename)
    counter = 0
    while True:
        name = filename if not counter else f"{stem} ({counter}){suffix}"
        destination = root / name
        try:
            handle = destination.open("xb")
        except FileExistsError:
            counter += 1
            continue
        try:
            with handle:
                while chunk := source.read(_BLOCK):
                    handle.write(chunk)
                if handle.tell() != size:
                    raise OSError("Incomplete upload")
        except (OSError, ValueError):
            destination.unlink(missing_ok=True)
            raise
        return name


def save_input_media(input_dir: str | Path, filename: str, source: BinaryIO) -> tuple[str, bool]:
    """Return the input-relative path and whether the file already existed."""
    if not valid_upload_name(filename):
        raise ValueError("Invalid filename")
    size = source.seek(0, os.SEEK_END)
    if not size:
        raise ValueError("Empty file")
    root = Path(input_dir).resolve(strict=True)
    # Run in a worker. Simultaneous drops must not see each other's partial files.
    with _UPLOAD_LOCK:
        for candidate in _candidates(root, filename):
            if _matches(candidate, source, size):
                return candidate.relative_to(root).as_posix(), True
        return _write_new(root, filename, source, size), False

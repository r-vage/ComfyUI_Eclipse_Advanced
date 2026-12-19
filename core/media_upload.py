"""Organize media under ComfyUI's input directory and reuse identical uploads."""

import os
import re
import stat
import threading
from pathlib import Path
from typing import BinaryIO

_BLOCK = 256 * 1024
_UPLOAD_LOCK = threading.Lock()

VIDEO_EXTENSIONS = {".mp4", ".webm", ".mkv", ".mov", ".avi", ".m4v", ".mpg", ".mpeg", ".ts"}
# Load Audio also accepts soundtracks in these video containers.
_VIDEO_CONTAINERS = VIDEO_EXTENSIONS | {".3g2", ".3gp", ".flv", ".m2ts", ".mts", ".ogv", ".wmv"}
_AUDIO_EXTENSIONS = {
    ".aac", ".ac3", ".aif", ".aifc", ".aiff", ".alac", ".amr", ".ape", ".au", ".caf",
    ".dts", ".eac3", ".flac", ".m4a", ".m4b", ".mka", ".mp2", ".mp3", ".oga", ".ogg",
    ".opus", ".wav", ".wave", ".weba", ".wma", ".wv",
}


def media_subfolder(filename: str) -> str:
    """Use the file format even when a video is dropped on Load Audio."""
    suffix = os.path.splitext(filename)[1].lower()
    if suffix in _VIDEO_CONTAINERS:
        return "videos"
    if suffix in _AUDIO_EXTENSIONS:
        return "audio"
    return ""


def valid_upload_name(name: str) -> bool:
    return bool(name and not any(c in name for c in ("/", "\\", ":", "\0", "..")))


def _candidates(root: Path, target: Path, filename: str):
    # A browser drop carries only the basename. Prefer the original name,
    # including in nested folders, before considering numbered uploads.
    yield target / filename
    if target != root:
        yield root / filename
    stem, suffix = os.path.splitext(filename)
    numbered = re.compile(re.escape(stem) + r" \([1-9][0-9]*\)" + re.escape(suffix))
    copies = []
    for folder, subdirs, files in os.walk(root, followlinks=False):
        subdirs[:] = sorted(name for name in subdirs if "\\" not in name)
        directory = Path(folder)
        if directory in (root, target):
            copies.extend(directory / name for name in files if numbered.fullmatch(name))
        elif filename in files:
            yield directory / filename
    yield from sorted(copies, key=lambda path: (path.parent != target, len(path.name), path.name))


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
    target = root / media_subfolder(filename)
    # Run in a worker. Simultaneous drops must not see each other's partial files.
    with _UPLOAD_LOCK:
        for candidate in _candidates(root, target, filename):
            if _matches(candidate, source, size):
                return candidate.relative_to(root).as_posix(), True
        if target != root:
            target.mkdir(exist_ok=True)
            if target.resolve(strict=True) != target:
                raise ValueError("Invalid media directory")
        name = _write_new(target, filename, source, size)
        return (target / name).relative_to(root).as_posix(), False

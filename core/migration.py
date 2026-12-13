# Install and update the bundled media and character defaults in this checkout.

import hashlib
import json
import os
import platform
import shutil
from pathlib import Path

from .config_store import ensure_private_config_permissions
from .default_files import copy_missing_example, extract_defaults_once
from .json_store import JsonStoreError, update_json_object
from .logger import log

_LOG_PREFIX = "Migration"
_MANIFEST_FILE = ".manifest.json"


def _file_hash(path: Path) -> str:
    # Compute SHA-256 hash of a file's contents.
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def extract_all_example_files(repo_root: str) -> int:
    """Install new examples and update only copies still matching the previous example."""
    defaults_path = os.path.join(repo_root, ".defaults")
    if os.path.islink(defaults_path) or not os.path.isdir(defaults_path):
        return 0

    _hide_on_windows(defaults_path)
    themes = extract_defaults_once(
        repo_root, "themes", ".theme-defaults.json", label="theme", log_prefix=_LOG_PREFIX,
    )
    extracted, updated = _extract_defaults_dir(defaults_path, repo_root)
    if extracted > 0:
        log.msg(_LOG_PREFIX, f"Extracted {extracted} new default file(s)")
    if updated > 0:
        log.msg(_LOG_PREFIX, f"Updated {updated} default file(s) (unmodified by user)")
    return themes + extracted + updated


def _hide_on_windows(path: str) -> None:
    # Set the Windows hidden attribute on a file/folder.
    # No-op on Linux/macOS (dot-prefix already hides it).
    if platform.system() != "Windows":
        return
    try:
        import ctypes

        windll = getattr(ctypes, "windll", None)
        if windll is None:
            return
        FILE_ATTRIBUTE_HIDDEN = 0x02
        attrs = windll.kernel32.GetFileAttributesW(path)
        if attrs != -1 and not (attrs & FILE_ATTRIBUTE_HIDDEN):
            windll.kernel32.SetFileAttributesW(path, attrs | FILE_ATTRIBUTE_HIDDEN)
    except Exception:
        pass


def _extract_defaults_dir(defaults_dir: str, output_dir: str) -> tuple[int, int]:
    defaults = Path(defaults_dir)
    result = None

    def install(manifest: dict) -> None:
        nonlocal result
        if not all(isinstance(digest, str) for digest in manifest.values()):
            raise JsonStoreError("Expected a mapping from filenames to hashes")
        result = _install_examples(defaults, Path(output_dir), manifest)

    try:
        path = defaults / _MANIFEST_FILE
        if path.is_symlink():
            raise JsonStoreError("Default file manifest may not be a symlink")
        update_json_object(path, install, default={})
    except (JsonStoreError, OSError, UnicodeError, RecursionError) as error:
        log.warning(_LOG_PREFIX, f"Could not update {_MANIFEST_FILE}. Preserving local files. {error}")
        if result is None:
            # Leave a damaged record untouched. With no trusted hashes we can
            # install missing defaults but cannot replace any existing file.
            return _install_examples(defaults, Path(output_dir), {})
    return result


def _install_examples(defaults: Path, output: Path, manifest: dict[str, str]) -> tuple[int, int]:
    extracted = updated = 0
    installed = {}
    pool_prefix = "prompts/shot_planner/"
    # Initialize an absent pool as a set. A partial existing pool can have
    # intentional deletions, including on an install with no previous manifest.
    existing_pool = (output / pool_prefix).is_dir()
    known_pool = any(name.startswith(pool_prefix) for name in manifest)
    for source in sorted(defaults.rglob("*.example")):
        if not source.is_file() or source.is_symlink():
            continue
        relative = source.relative_to(defaults).with_suffix("")
        name = relative.as_posix()
        target = output / relative
        previous = manifest.get(name)
        try:
            digest = _file_hash(source)
            if name.startswith("themes/"):
                # The one-time theme installer owns these files.
                installed[name] = digest
                continue
            if target.is_symlink() or any((output / parent).is_symlink() for parent in relative.parents if parent.parts):
                raise OSError("Default destination is a symlink")
            if not target.exists():
                if name.startswith(pool_prefix):
                    preserve = existing_pool and (previous is not None or not known_pool)
                else:
                    preserve = previous is not None
                if not preserve:
                    extracted += copy_missing_example(source, target, output)
            elif (previous is not None and previous != digest and name != "config.json"
                  and target.is_file() and _file_hash(target) == previous):
                # Config is merged by field below. Preserve customized copies.
                shutil.copy2(source, target)
                updated += 1
            installed[name] = digest
        except OSError as error:
            log.warning(_LOG_PREFIX, f"Could not install {name}. {error}")
            if previous is not None:
                installed[name] = previous
    manifest.clear()
    manifest.update(installed)
    return extracted, updated


def _merge_config_fields(repo_root: str) -> None:
    # Ensure config.json has all keys defined in .defaults/config.json.example.
    # Adds missing keys with their default values. Never overwrites existing keys.
    # This handles new Eclipse fields when .example extraction preserves a
    # user-modified configuration file.
    config_path = os.path.join(repo_root, "config.json")
    example_path = os.path.join(repo_root, ".defaults", "config.json.example")
    if os.path.islink(config_path) or not os.path.isfile(config_path) or not os.path.isfile(example_path):
        return
    try:
        with open(example_path, "r", encoding="utf-8") as default_file:
            default_config = json.load(default_file)
        if not isinstance(default_config, dict):
            raise ValueError("default config root must be an object")
    except (json.JSONDecodeError, OSError, ValueError) as e:
        log.warning(_LOG_PREFIX, f"Could not read config for field merge: {e}")
        return

    added = []
    try:
        def merge_defaults(user_config: dict) -> None:
            for key, value in default_config.items():
                if key not in user_config:
                    user_config[key] = value
                    if key != "_comments":
                        added.append(key)

            default_comments = default_config.get("_comments")
            user_comments = user_config.get("_comments")
            if isinstance(default_comments, dict) and isinstance(user_comments, dict):
                for comment_key, comment_value in default_comments.items():
                    if comment_key not in user_comments:
                        user_comments[comment_key] = comment_value

        update_json_object(config_path, merge_defaults, private=True)
        if added:
            log.msg(
                _LOG_PREFIX,
                f"Added {len(added)} new config field(s): {', '.join(added)}",
            )
    except (JsonStoreError, OSError) as e:
        log.warning(_LOG_PREFIX, f"Could not write merged config: {e}")


def run_migrations(repo_root: str | None = None) -> None:
    root = repo_root or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    extract_all_example_files(root)
    _merge_config_fields(root)
    config = Path(root) / "config.json"
    if not config.is_symlink():
        ensure_private_config_permissions(config)

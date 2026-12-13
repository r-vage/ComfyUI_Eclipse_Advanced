# Resolve and fingerprint the still images used by video timelines.
import hashlib
from pathlib import Path

import folder_paths

IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".gif", ".tiff", ".tif", ".mpo"}


def source_image_path(config):
    source = config["source"]
    filename = config["files"][source].replace("\\", "/")
    if not filename or filename == "none":
        raise ValueError("Select an image in the file picker.")
    base = Path(folder_paths.get_output_directory() if source == "output" else folder_paths.get_input_directory()).resolve()
    path = (base / filename).resolve()
    if not path.is_relative_to(base) or not path.is_file() or path.suffix.lower() not in IMAGE_EXTENSIONS:
        raise ValueError(f"Image is missing or outside the {source} folder: {filename}")
    return path


def file_fingerprint(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()

"""Write an index atomically with user-only permissions."""

import json
import os
import tempfile

from galeria.core.local_files import sync_directory


def save_index(path: str, data: dict) -> None:
    directory = os.path.dirname(path)
    fd, temporary = tempfile.mkstemp(dir=directory, prefix=".index-")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            json.dump(data, stream, ensure_ascii=True, indent=2)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
        sync_directory(directory)
    finally:
        if os.path.lexists(temporary):
            os.unlink(temporary)

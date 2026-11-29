"""Where uploaded files live.

Only `LocalStorage` (a folder on disk) exists today. Code elsewhere talks to this small
interface (`save`, `delete`, `exists`), so an S3-compatible backend (S3, Cloudflare R2,
Azure Blob via its S3 API...) can be added later without touching the routes.
"""

import os
from pathlib import Path


class LocalStorage:
    def __init__(self, root):
        self.root = Path(root).resolve()

    def _path(self, key):
        path = (self.root / key).resolve()
        # Never let a crafted key escape the upload folder.
        if self.root != path and self.root not in path.parents:
            raise ValueError("invalid storage key")
        return path

    def save(self, key, data):
        path = self._path(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(path.name + ".tmp")
        tmp.write_bytes(data)
        os.replace(tmp, path)  # atomic: readers never see a half-written file

    def delete(self, key):
        try:
            self._path(key).unlink()
        except FileNotFoundError:
            pass

    def exists(self, key):
        return self._path(key).is_file()

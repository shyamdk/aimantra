"""Where files live (docs/03 §3): a `Storage` interface with a local-folder implementation. Keys are
relative paths such as `assets/ab/abcd….jpg`; an S3-compatible implementation can replace this later."""

from __future__ import annotations

from pathlib import Path
from typing import Protocol

from aimantra.core.config import get_settings


class Storage(Protocol):
    def put(self, key: str, data: bytes) -> None: ...
    def get(self, key: str) -> bytes: ...
    def exists(self, key: str) -> bool: ...
    def local_path(self, key: str) -> Path: ...


class LocalStorage:
    def __init__(self, root: Path):
        self.root = root.resolve()

    def _path(self, key: str) -> Path:
        p = (self.root / key).resolve()
        if not p.is_relative_to(self.root) or key.startswith("/"):
            raise ValueError(f"bad storage key {key!r}")
        return p

    def put(self, key: str, data: bytes) -> None:
        p = self._path(key)
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_suffix(p.suffix + ".part")
        tmp.write_bytes(data)
        tmp.replace(p)  # never a half-written file under the real name

    def get(self, key: str) -> bytes:
        return self._path(key).read_bytes()

    def exists(self, key: str) -> bool:
        return self._path(key).is_file()

    def local_path(self, key: str) -> Path:
        return self._path(key)


_storage: Storage | None = None


def storage() -> Storage:
    global _storage
    if _storage is None:
        _storage = LocalStorage(get_settings().media_root)
    return _storage


def set_storage(replacement: Storage | None) -> None:
    """For tests."""
    global _storage
    _storage = replacement

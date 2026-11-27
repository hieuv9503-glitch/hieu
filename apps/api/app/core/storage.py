from pathlib import Path

from .config import settings


def _root() -> Path:
    p = Path(settings.storage_dir)
    p.mkdir(parents=True, exist_ok=True)
    return p


def save(key: str, data: bytes) -> None:
    (_root() / key).write_bytes(data)


def path(key: str) -> Path:
    return _root() / key


def delete(key: str | None) -> None:
    if key:
        (_root() / key).unlink(missing_ok=True)

from pathlib import Path

from .config import settings


def _root() -> Path:
    p = Path(settings.documents_dir or settings.storage_dir)
    if not p.is_absolute():
        # Nếu đang đứng ở apps/api mà thư mục documents nằm ở thư mục cha:
        if not p.exists() and (Path("..") / p).exists():
            p = (Path("..") / p).resolve()
        else:
            p = p.resolve()
    p.mkdir(parents=True, exist_ok=True)
    return p


def save(key: str, data: bytes) -> None:
    (_root() / key).write_bytes(data)


def path(key: str) -> Path:
    return _root() / key


def delete(key: str | None) -> None:
    if key:
        (_root() / key).unlink(missing_ok=True)


def list_files() -> list[Path]:
    """Trả về danh sách các file trong thư mục lưu trữ tài liệu."""
    root = _root()
    return [f for f in root.iterdir() if f.is_file() and not f.name.startswith(".")]

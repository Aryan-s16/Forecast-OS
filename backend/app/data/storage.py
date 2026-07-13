"""Private local raw-file storage used by the Phase 3 Docker development stack."""

from hashlib import sha256
from pathlib import Path

from app.core.config import get_settings


def content_checksum(payload: bytes) -> str:
    return sha256(payload).hexdigest()


def _storage_root() -> Path:
    root = Path(get_settings().raw_upload_dir).expanduser().resolve()
    root.mkdir(parents=True, exist_ok=True)
    return root


def store_raw_csv(payload: bytes, checksum: str) -> str:
    """Store a raw file once by hash and return a storage-relative provenance key."""
    key = f"{checksum}.csv"
    path = _storage_root() / key
    if not path.exists():
        path.write_bytes(payload)
    return key


def read_raw_file(storage_key: str) -> bytes:
    root = _storage_root()
    candidate = (root / storage_key).resolve()
    if root not in candidate.parents or not candidate.is_file():
        raise FileNotFoundError("Raw source file is unavailable")
    return candidate.read_bytes()

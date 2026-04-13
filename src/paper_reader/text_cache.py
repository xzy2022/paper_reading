"""JSON cache helpers for page-level extraction results."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

from paper_reader.paths import get_text_cache_root


def compute_file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as file_obj:
        for chunk in iter(lambda: file_obj.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def load_page_cache(
    *,
    paper_hash: str,
    mode: str,
    page_index: int,
    backend: str = "pymupdf",
    sort: bool = True,
) -> dict[str, Any] | None:
    cache_path = build_cache_path(
        paper_hash=paper_hash,
        mode=mode,
        page_index=page_index,
        backend=backend,
        sort=sort,
    )
    if not cache_path.exists():
        return None

    return json.loads(cache_path.read_text(encoding="utf-8"))


def write_page_cache(
    *,
    paper_hash: str,
    mode: str,
    page_index: int,
    payload: dict[str, Any],
    backend: str = "pymupdf",
    sort: bool = True,
) -> Path:
    cache_path = build_cache_path(
        paper_hash=paper_hash,
        mode=mode,
        page_index=page_index,
        backend=backend,
        sort=sort,
    )
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    cache_path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return cache_path


def build_cache_path(
    *,
    paper_hash: str,
    mode: str,
    page_index: int,
    backend: str = "pymupdf",
    sort: bool = True,
) -> Path:
    file_name = f"{backend}_{mode}_sort-{int(sort)}_page-{page_index}.json"
    return get_text_cache_root() / paper_hash / file_name

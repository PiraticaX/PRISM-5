"""Serves the product documentation (documentation/*.md) to authenticated users for in-application reading."""
from __future__ import annotations

import re

from fastapi import APIRouter, Depends
from fastapi.responses import PlainTextResponse

from ..config import REPO_ROOT
from ..deps import Principal, current_principal
from ..errors import ApiError

router = APIRouter(prefix="/api/library", tags=["docs"])
DOCS = REPO_ROOT / "documentation"
_NAME = re.compile(r"^[A-Za-z0-9_.-]+\.md$")


def _title(path) -> str:
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        if line.startswith("# "):
            return line[2:].strip()
    return path.stem


@router.get("")
def list_docs(p: Principal = Depends(current_principal)):
    if not DOCS.exists():
        return {"documents": [], "note": "documentation/ directory not present in this deployment."}
    return {"documents": [{"name": f.name, "title": _title(f), "bytes": f.stat().st_size} for f in sorted(DOCS.glob("*.md"))]}


@router.get("/{name}", response_class=PlainTextResponse)
def get_doc(name: str, p: Principal = Depends(current_principal)):
    if not _NAME.match(name):
        raise ApiError(400, "INVALID_NAME", "Invalid document name.")
    f = (DOCS / name).resolve()
    if f.parent != DOCS.resolve() or not f.exists():
        raise ApiError(404, "NOT_FOUND", "Document not found.")
    return PlainTextResponse(f.read_text(encoding="utf-8", errors="replace"), media_type="text/markdown; charset=utf-8")

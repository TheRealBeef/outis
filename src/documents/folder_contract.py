"""Library folder HTTP contract (routes, UI). Research folders come from research projects."""
from __future__ import annotations

from typing import List, Literal, Optional, TypedDict

FOLDERS = "/api/document/folders"
FOLDER = "/api/document/folders/{folder_id}"
FOLDER_MOVE_DOCS = "/api/document/folders/move"

Area = Literal["library", "research"]


class FolderOut(TypedDict):
    id: str
    parent_id: Optional[str]
    name: str
    area: Area
    sort_order: int
    pinned: bool
    archived: bool
    doc_count: int
    created_at: str
    updated_at: str


class FolderTreeOut(TypedDict):
    folders: List[FolderOut]


class FolderCreateIn(TypedDict, total=False):
    name: str
    parent_id: Optional[str]
    area: Area


class FolderPatchIn(TypedDict, total=False):
    name: str
    parent_id: Optional[str]
    sort_order: int
    pinned: bool


class FolderMoveDocsIn(TypedDict):
    doc_ids: List[str]
    folder_id: Optional[str]



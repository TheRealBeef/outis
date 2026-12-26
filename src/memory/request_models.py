"""Memory API request bodies."""
from typing import Optional

from pydantic import BaseModel, Field, field_validator


class MemoryAddRequest(BaseModel):
    text: str = Field(..., min_length=1, max_length=5000, description="Memory text")
    kind: str = Field(default="fact", description="Atom kind: fact, pref, rule or target")
    scope: Optional[str] = Field(default=None, description="global, project:<pj-id> or chat (target for session_id only)")
    anchor: Optional[str] = Field(default=None, description="rule / pref: tool:<name> or folder:<Folder>")
    subject: Optional[str] = Field(default=None, description="Subject page title")
    source: str = Field(default="user", description="Memory source")
    session_id: Optional[str] = Field(default=None, description="Associated session ID")
    origin: Optional[str] = Field(default=None, description="manual or import (no session)")

    @field_validator('kind')
    @classmethod
    def validate_kind(cls, v):
        return str(v or "").strip() or 'fact'

"""Chat API request / response bodies."""
from typing import List, Optional

from pydantic import BaseModel, Field, field_validator


class ChatRequest(BaseModel):
    message: str = Field(..., min_length=1, max_length=50000, description="Chat message")
    session: str = Field(..., description="Session ID")
    attachments: Optional[List[str]] = Field(default=[], description="Attachment IDs")
    use_web: Optional[bool] = Field(default=None, description="Enable web search (unset: the user's Web toggle)")
    use_research: Optional[bool] = Field(default=False, description="Enable research")
    time_filter: Optional[str] = Field(default=None, description="Time filter for search")
    preset_id: Optional[str] = Field(default=None, description="Preset identifier")
    selected_endpoint_id: Optional[str] = Field(default=None, description="Selected model endpoint ID")
    reasoning_effort: Optional[str] = Field(default=None, description="Reasoning effort override")
    
    @field_validator('message')
    @classmethod
    def clean_message(cls, v):
        return v.strip()
    
    @field_validator('time_filter')
    @classmethod
    def validate_time_filter(cls, v):
        if v is not None and v not in ['day', 'week', 'month', 'year']:
            return None
        return v


class PresetUpdateRequest(BaseModel):
    """Chat Overrides window (prefix/suffix on each message). Personas: /api/personas."""
    enabled: bool = Field(
        True,
        description="Whether the overrides are on"
    )
    inject_prefix: str = Field(
        "",
        max_length=5000,
        description="Text to prepend to each outgoing user message"
    )
    inject_suffix: str = Field(
        "",
        max_length=5000,
        description="Text to append to each outgoing user message"
    )


class SessionResponse(BaseModel):
    id: str = Field(..., description="Session ID")
    name: str = Field(..., description="Session name")
    model: str = Field(..., description="Model being used")
    archived: bool = Field(default=False, description="Whether session is archived")
    cwd: Optional[str] = Field(default=None, description="Persisted workspace cwd")

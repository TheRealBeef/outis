"""Dependency-neutral types shared by tool parsing and tool execution."""

from collections import namedtuple

from core.jsonutil import clean_text
from src.tools.categories import BUILTIN_TOOLS
from src.trust.security import BUILTIN_EMAIL_TOOLS


class ToolBlock(namedtuple("ToolBlock", ["tool_type", "content"])):
    __slots__ = ()

    def __new__(cls, tool_type, content):
        return super().__new__(cls, clean_text(tool_type), clean_text(content))


# No src.tools.impl imports: parser must load without tool implementations. Every built-in tool is a fence
# tag (src/tools/categories.py).
TOOL_TAGS = set(BUILTIN_TOOLS) | BUILTIN_EMAIL_TOOLS

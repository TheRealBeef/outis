"""Dependency-neutral types shared by tool parsing and tool execution."""

from collections import namedtuple

from src.tools.categories import BUILTIN_TOOLS
from src.trust.security import BUILTIN_EMAIL_TOOLS


ToolBlock = namedtuple("ToolBlock", ["tool_type", "content"])

# No src.tools.impl imports: parser must load without tool implementations. Every built-in tool is a fence
# tag (src/tools/categories.py).
TOOL_TAGS = set(BUILTIN_TOOLS) | BUILTIN_EMAIL_TOOLS

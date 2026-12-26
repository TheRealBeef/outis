"""Tool handler registry: tool name -> execute callable."""

from src.tools.impl.subprocess_tools import BashTool, HostShellTool, PythonTool
from src.tools.impl.web_tools import WebSearchTool, WebFetchTool, YouTubeTool
from src.tools.impl.weather_tools import WeatherTool
from src.tools.impl.media_tools import ExtractTextTool, InspectMediaTool, TranscribeMediaTool
from src.tools.impl.filesystem_tools import (
    ReadFileTool, WriteFileTool, EditFileTool, ApplyPatchTool, LsTool, GlobTool, GrepTool, GetWorkspaceTool,
)
from src.tools.impl.archive_tools import ExtractArchiveTool
from src.tools.impl.document_tools import (
    CreateDocumentTool, UpdateDocumentTool, EditDocumentTool, SuggestDocumentTool, ManageDocumentTool,
)
from src.tools.impl.interaction_tools import (
    AskLookoutTool, AskUserTool, ProposePlanTool, SendUserTool, SetDeliveryTool, SuggestPersonaTool,
)
from src.tools.impl.plan_tools import (
    LogPlanItemTool, ReportPlanCheckTool, UpdateAcceptanceTool, UpdateStepsTool,
)
from src.tools.impl.model_interaction_tools import ChatWithModelTool
from src.tools.impl.goal import UpdateGoalTool
from src.tools.impl.lead import LeadWorkersTool
from src.tools.impl.bg_job_tools import ManageBgJobsTool
from src.tools.impl.session_tools import (
    CreateSessionTool, ListSessionsTool, SendToSessionTool, ManageSessionTool,
)
from src.tools.impl.admin_tools import ADMIN_TOOL_HANDLERS
from src.tools.impl.forge_issue_tools import ChangeIssueTool, FindIssuesTool


TOOL_HANDLERS = {
    "bash": BashTool().execute,
    "host_shell": HostShellTool().execute,
    "python": PythonTool().execute,
    "web_search": WebSearchTool().execute,
    "get_weather": WeatherTool().execute,
    "web_fetch": WebFetchTool().execute,
    "youtube_tool": YouTubeTool().execute,
    "inspect_media": InspectMediaTool().execute,
    "extract_text": ExtractTextTool().execute,
    "transcribe_media": TranscribeMediaTool().execute,
    "read_file": ReadFileTool().execute,
    "write_file": WriteFileTool().execute,
    "edit_file": EditFileTool().execute,
    "apply_patch": ApplyPatchTool().execute,
    "ls": LsTool().execute,
    "glob": GlobTool().execute,
    "grep": GrepTool().execute,
    "create_document": CreateDocumentTool().execute,
    "update_document": UpdateDocumentTool().execute,
    "edit_document": EditDocumentTool().execute,
    "suggest_document": SuggestDocumentTool().execute,
    "manage_documents": ManageDocumentTool().execute,
    "get_workspace": GetWorkspaceTool().execute,
    "extract_archive": ExtractArchiveTool().execute,
    "ask_user": AskUserTool().execute,
    "update_steps": UpdateStepsTool().execute,
    "log_plan_item": LogPlanItemTool().execute,
    "update_acceptance": UpdateAcceptanceTool().execute,
    "report_plan_check": ReportPlanCheckTool().execute,
    "propose_plan": ProposePlanTool().execute,
    "suggest_persona": SuggestPersonaTool().execute,
    "ask_lookout": AskLookoutTool().execute,
    "set_delivery": SetDeliveryTool().execute,
    "send_user": SendUserTool().execute,
    "update_goal": UpdateGoalTool().execute,
    "lead_workers": LeadWorkersTool().execute,
    "chat_with_model": ChatWithModelTool().execute,
    "manage_bg_jobs": ManageBgJobsTool().execute,
    "create_session": CreateSessionTool().execute,
    "list_sessions": ListSessionsTool().execute,
    "send_to_session": SendToSessionTool().execute,
    "manage_session": ManageSessionTool().execute,
    "find_issues": FindIssuesTool().execute,
    "change_issue": ChangeIssueTool().execute,
}
TOOL_HANDLERS.update(ADMIN_TOOL_HANDLERS)
from src.tools.request import RequestToolsTool  # noqa: E402
TOOL_HANDLERS["request_tools"] = RequestToolsTool().execute
from src.tools.use_tool import UseToolTool  # noqa: E402
TOOL_HANDLERS["use_tool"] = UseToolTool().execute

MAX_AGENT_ROUNDS = 20
SHELL_TIMEOUT = 60
PYTHON_TIMEOUT = 30

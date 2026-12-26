"""Research HTTP contract (routes, UI, agent tools)."""
from __future__ import annotations

from typing import Any, Dict, List, Literal, Optional, TypedDict

# ── Paths ─────────────────────────────────────────────────────────────────
PROJECTS = "/api/research/projects"
PROJECT = "/api/research/projects/{project_id}"
PROJECT_ANSWERS = "/api/research/projects/{project_id}/answers"
PROJECT_SOURCES = "/api/research/projects/{project_id}/sources"
PROJECT_SOURCE = "/api/research/projects/{project_id}/sources/{source_id}"
PROJECT_FINDINGS = "/api/research/projects/{project_id}/findings"
PROJECT_DRAFTS = "/api/research/projects/{project_id}/drafts"
PROJECT_DIG = "/api/research/projects/{project_id}/dig"
PROJECT_REVISE = "/api/research/projects/{project_id}/revise"
PROJECT_CHANGES = "/api/research/projects/{project_id}/changes"
PROJECT_CHANGE_REVERT = "/api/research/projects/{project_id}/changes/{event_id}/revert"
PROJECT_SOURCE_RESTORE = "/api/research/projects/{project_id}/sources/{source_id}/restore"
PROJECT_FINDING_RESTORE = "/api/research/projects/{project_id}/findings/{finding_id}/restore"
PROJECT_PIN = "/api/research/projects/{project_id}/pin"
PROJECT_ARCHIVE = "/api/research/projects/{project_id}/archive"
PROJECT_PROPOSALS = "/api/research/projects/{project_id}/proposals"
PRESETS = "/api/research/presets"
PRESET = "/api/research/presets/{name}"
TIDY = "/api/research/tidy"
LEGACY_START = "/api/research/start"

DOCUMENT_EXPORT_DOCX = "/api/document/{doc_id}/export-docx"

Status = Literal["draft", "awaiting_answers", "running", "writing", "done", "error", "cancelled"]


# ── Projects ──────────────────────────────────────────────────────────────
class Question(TypedDict, total=False):
    id: str
    text: str
    why: str
    options: List[str]
    default: str


class QuestionRound(TypedDict, total=False):
    round: int
    questions: List[Question]
    answers: Dict[str, str]
    skipped: bool
    asked_at: str
    answered_at: Optional[str]


class ProjectCreateIn(TypedDict, total=False):
    question: str
    title: str
    spec: Dict[str, Any]
    folder_id: Optional[str]
    session_id: Optional[str]


class ProjectCreateOut(TypedDict, total=False):
    id: str
    status: Status
    questions: List[Question]


class ProjectDocRef(TypedDict):
    doc_id: str
    kind: Literal["brief", "sources", "findings", "outline", "log", "draft", "final", "summary"]
    title: str
    read_only: bool
    archived: bool


class ProjectCounts(TypedDict):
    sources: int
    sources_included: int
    findings: int
    drafts: int
    open_comments: int
    pending_proposals: int
    changes: int


class ProjectSummaryOut(TypedDict):
    id: str
    title: str
    question: str
    status: Status
    phase: Optional[str]
    pinned: bool
    archived: bool
    folder_id: Optional[str]
    format: str
    created_at: str
    updated_at: str
    finished_at: Optional[str]


class ProjectListOut(TypedDict):
    projects: List[ProjectSummaryOut]
    total: int


class ProjectOut(ProjectSummaryOut, total=False):
    spec: Dict[str, Any]
    spec_text: str
    questions: List[QuestionRound]
    current_draft_id: Optional[str]
    docs: List[ProjectDocRef]
    counts: ProjectCounts
    drafts: List["DraftOut"]
    run_id: Optional[str]
    error: Optional[str]
    tidied_at: Optional[str]
    notebook_path: Optional[str]
    report_path: Optional[str]
    wiki_filed: Optional[Dict[str, Any]]  # "Add to wiki" {pages, at}; None = never


class AnswersIn(TypedDict, total=False):
    round: int
    answers: Dict[str, str]
    skip: bool


class SourceOut(TypedDict):
    id: str
    kind: Literal["web", "library", "upload"]
    url: Optional[str]
    doc_id: Optional[str]
    upload_id: Optional[str]
    title: Optional[str]
    source_class: str
    class_reasons: List[str]
    score: int
    included: bool
    user_override: Optional[Literal["include", "exclude"]]
    topic: Optional[str]
    published: Optional[str]
    finding_count: int
    agent_excluded: bool  # dropped by revision (user override wins)
    agent_reason: Optional[str]
    revision: Optional[int]


class SourcesOut(TypedDict):
    sources: List[SourceOut]


class SourcePatchIn(TypedDict, total=False):
    override: Optional[Literal["include", "exclude"]]
    source_class: str


class FindingOut(TypedDict):
    id: str
    source_id: Optional[str]
    claim: str
    quote: Optional[str]
    quote_verified: bool
    confidence: Optional[float]
    topic: Optional[str]
    round: int
    focus: Optional[str]
    group_id: Optional[str]
    contradicts: List[str]
    status: Literal["active", "merged", "dropped"]
    drop_reason: Optional[str]
    history: List[Dict[str, Any]]
    revision: Optional[int]


class FindingsOut(TypedDict):
    findings: List[FindingOut]


class DraftIn(TypedDict, total=False):
    spec: Dict[str, Any]
    feedback: str
    from_draft_id: Optional[str]


class DraftOut(TypedDict, total=False):
    id: str
    number: int
    doc_id: Optional[str]
    status: Literal["writing", "done", "error"]
    format: str
    feedback: Optional[str]
    parent_draft_id: Optional[str]
    check_report: Dict[str, Any]
    created_at: str


class DigIn(TypedDict, total=False):
    focus: str
    max_rounds: int


class ReviseIn(TypedDict, total=False):
    feedback: str
    rounds: int
    cleanup: bool
    new_draft: bool


class ChangeOut(TypedDict):
    id: int
    change: Literal["exclude_source", "drop_finding", "revise_finding"]
    target_id: str
    reason: str
    revision: Optional[int]
    data: Dict[str, Any]
    label: str
    reverted: bool
    reverted_at: Optional[str]
    created_at: str


class TidyOut(TypedDict):
    condensed: List[str]
    skipped: List[Dict[str, str]]
    purged: List[str]


class PresetsOut(TypedDict):
    builtin: Dict[str, Dict[str, Any]]
    labels: Dict[str, str]
    user: Dict[str, Dict[str, Any]]



"""Application exceptions."""

class SessionNotFoundError(Exception):
    """Session not found."""
    def __init__(self, session_id: str):
        self.session_id = session_id
        super().__init__(f"Session '{session_id}' not found")

class InvalidFileUploadError(Exception):
    """Upload failed validation."""
    def __init__(self, message: str, filename: str = None):
        self.filename = filename
        self.message = message
        super().__init__(message)

class LLMServiceError(Exception):
    """LLM service communication error."""
    def __init__(self, message: str, endpoint: str = None):
        self.endpoint = endpoint
        self.message = message
        super().__init__(message)

class WebSearchError(Exception):
    """Web search error."""
    def __init__(self, message: str, query: str = None):
        self.query = query
        self.message = message
        super().__init__(message)

class VaultError(Exception):
    """Vault operation refused (bad path, too large, ...). Lives in core so features below the vault (projects)
    can subclass it without importing the vault; ``src.vault.store.VaultError`` is this class."""


class StaleDecision(Exception):
    """A decision answered after its subject changed or went. Routes raise it; the app answers HTTP 409 ``{"code":
    "stale", "detail"}`` (``install_stale_handler``) and the card closes itself
    (static/js/notify/decisionRow.js)."""
    def __init__(self, message: str = "", ref: str = None):
        from src.constants import DECISION_STALE_TEXT
        self.message = message or DECISION_STALE_TEXT
        self.ref = ref
        super().__init__(self.message)


def stale_body(exc: "StaleDecision") -> dict:
    from src.constants import DECISION_STALE_CODE
    body = {"code": DECISION_STALE_CODE, "detail": exc.message}
    if exc.ref:
        body["ref"] = exc.ref
    return body


def install_stale_handler(app) -> None:
    """``StaleDecision`` -> 409 ``{"code": "stale", "detail", "ref"?}``."""
    from fastapi.responses import JSONResponse

    @app.exception_handler(StaleDecision)
    async def _stale(_request, exc: StaleDecision):
        return JSONResponse(status_code=409, content=stale_body(exc))

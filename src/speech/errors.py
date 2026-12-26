"""Speech failures with a reason people can act on (routes, tools, video narration)."""


class SpeechError(RuntimeError):
    """Engine refused or failed. ``code``: off | no_engine | bad_audio | bad_language | too_long | failed.
    ``status``: HTTP status the routes answer with."""

    STATUS = {"off": 503, "no_engine": 503, "bad_audio": 422, "bad_language": 422, "too_long": 413,
              "empty": 400, "failed": 502}

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message

    @property
    def status(self) -> int:
        return self.STATUS.get(self.code, 502)


def reason(exc: BaseException) -> str:
    """One line for people: the exception's own text, else its type."""
    text = " ".join(str(exc).split())
    return text[:300] if text else type(exc).__name__

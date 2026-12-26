"""JSON rendered by the caller's thread.

A sync route's dict is rendered by FastAPI on the event loop (json.dumps of a multi-MB tree / name list
stalled every other request 70-230 ms). Big sync routes return ``rendered(obj)`` instead: same bytes
as ``JSONResponse``, rendered in the worker thread."""
import json

from fastapi.encoders import jsonable_encoder
from starlette.responses import Response


def rendered(obj, status_code: int = 200) -> Response:
    body = json.dumps(obj, ensure_ascii=False, allow_nan=False, indent=None, separators=(",", ":"),
                      default=jsonable_encoder).encode("utf-8")
    return Response(body, status_code=status_code, media_type="application/json")

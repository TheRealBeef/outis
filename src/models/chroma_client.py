"""ChromaDB over HTTP (standalone service): the v2 API calls the app uses."""

import logging
import os
import socket
from typing import Any, Dict, List, Optional, Sequence
from urllib.parse import quote

import httpx

from src.constants import CHROMA_REQUEST_TIMEOUT_SECONDS

logger = logging.getLogger(__name__)

_client = None

_CONNECT_TIMEOUT = float(os.getenv("CHROMADB_CONNECT_TIMEOUT", "2.0"))
_COLLECTIONS = "/tenants/default_tenant/databases/default_database/collections"


class ChromaError(RuntimeError):
    """ChromaDB refused the request or sent an unusable reply."""


class ChromaNotFound(ChromaError):
    """No such collection."""


class ChromaUnavailable(ChromaError):
    """No reply: connection failed or timed out."""


def _vectors(rows: Sequence[Sequence[float]]) -> List[List[float]]:
    return [[float(x) for x in row] for row in rows]


class ChromaCollection:
    """One collection; vectors always come from the caller."""

    def __init__(self, client: "ChromaClient", data: Any):
        if not isinstance(data, dict) or not data.get("id") or not data.get("name"):
            raise ChromaError("ChromaDB sent an unexpected collection reply")
        self.id = str(data["id"])
        self.name = data["name"]
        self.metadata: Dict[str, Any] = data.get("metadata") or {}
        self._client = client

    def _call(self, method: str, action: str, body: Optional[dict] = None) -> Any:
        return self._client.request(method, f"{_COLLECTIONS}/{quote(self.id, safe='')}/{action}", body)

    def _rows(self, action: str, body: dict) -> Dict[str, Any]:
        reply = self._call("POST", action, body)
        if not isinstance(reply, dict) or not isinstance(reply.get("ids"), list):
            raise ChromaError(f"ChromaDB sent an unexpected {action} reply")
        return reply

    def _write(self, action: str, ids, embeddings, documents, metadatas) -> None:
        self._call("POST", action, {
            "ids": list(ids), "embeddings": _vectors(embeddings), "metadatas": metadatas,
            "documents": documents, "uris": None,
        })

    def count(self) -> int:
        reply = self._call("GET", "count?read_level=index_and_wal")
        if type(reply) is not int:
            raise ChromaError("ChromaDB sent an unexpected count reply")
        return reply

    def get(self, ids: Optional[Sequence[str]] = None, where: Optional[dict] = None,
            include: Sequence[str] = ("metadatas", "documents")) -> Dict[str, Any]:
        """Column lists by name; None for a column not in ``include``."""
        return self._rows("get", {
            "ids": None if ids is None else list(ids), "where": where, "limit": None, "offset": None,
            "where_document": None, "include": list(include),
        })

    def query(self, query_embeddings, n_results: int, where: Optional[dict] = None,
              include: Sequence[str] = ("metadatas", "documents", "distances")) -> Dict[str, Any]:
        """As ``get``, one inner list per query vector."""
        return self._rows("query", {
            "ids": None, "query_embeddings": _vectors(query_embeddings), "n_results": n_results,
            "where": where, "where_document": None, "include": list(include),
        })

    def add(self, ids, embeddings, documents, metadatas) -> None:
        self._write("add", ids, embeddings, documents, metadatas)

    def upsert(self, ids, embeddings, documents, metadatas) -> None:
        self._write("upsert", ids, embeddings, documents, metadatas)

    def delete(self, ids: Sequence[str]) -> None:
        # never send an empty filter
        if ids:
            self._call("POST", "delete", {"ids": list(ids), "where": None, "where_document": None})


class ChromaClient:
    """Pooled and thread-safe. Writes are never retried."""

    def __init__(self, host: str, port: int):
        netloc = f"[{host}]" if ":" in host else host
        self._http = httpx.Client(
            base_url=f"http://{netloc}:{port}/api/v2",
            timeout=httpx.Timeout(CHROMA_REQUEST_TIMEOUT_SECONDS, connect=_CONNECT_TIMEOUT),
            follow_redirects=False, trust_env=False,
        )

    def request(self, method: str, path: str, body: Optional[dict] = None) -> Any:
        try:
            response = self._http.request(method, path, json=body)
        except httpx.TransportError as e:
            raise ChromaUnavailable(f"ChromaDB did not answer: {type(e).__name__}") from e
        try:
            reply = response.json()
        except ValueError:
            reply = None
            if response.is_success:
                raise ChromaError("ChromaDB sent a reply that is not JSON") from None
        if not response.is_success:
            # message only from Chroma's own error shape: other bodies may echo the request
            known = reply if isinstance(reply, dict) and reply.get("error") else {}
            name = str(known.get("error", ""))
            text = f"ChromaDB HTTP {response.status_code} {name}: {str(known.get('message', ''))[:200]}".rstrip(": ")
            missing = response.status_code == 404 or name in ("NotFoundError", "InvalidCollectionException")
            raise (ChromaNotFound if missing else ChromaError)(text)
        return reply

    def heartbeat(self) -> None:
        reply = self.request("GET", "/heartbeat")
        if not isinstance(reply, dict) or "nanosecond heartbeat" not in reply:
            raise ChromaError("ChromaDB sent an unexpected heartbeat reply")

    def get_collection(self, name: str) -> ChromaCollection:
        return ChromaCollection(self, self.request("GET", f"{_COLLECTIONS}/{quote(name, safe='')}"))

    def get_or_create_collection(self, name: str, metadata: Dict[str, Any]) -> ChromaCollection:
        """``metadata`` also carries the distance (``hnsw:space``); an existing collection keeps its own."""
        return ChromaCollection(self, self.request("POST", _COLLECTIONS, {
            "name": name, "metadata": metadata, "configuration": None, "schema": None, "get_or_create": True,
        }))

    def delete_collection(self, name: str) -> None:
        self.request("DELETE", f"{_COLLECTIONS}/{quote(name, safe='')}")


def _port_open(host: str, port: int, timeout: float = None) -> bool:
    try:
        with socket.create_connection((host, port), timeout=timeout or _CONNECT_TIMEOUT):
            return True
    except OSError:
        return False


def get_chroma_client() -> ChromaClient:
    """Get or create singleton client. Raises RuntimeError if unavailable."""
    global _client
    if _client is not None:
        return _client

    host = os.getenv("CHROMADB_HOST", "localhost")
    port = int(os.getenv("CHROMADB_PORT", "8100"))

    if not _port_open(host, port):
        raise ChromaUnavailable(
            f"ChromaDB is not reachable at {host}:{port}. Start the ChromaDB "
            f"service (e.g. `docker compose up chromadb`) or set CHROMADB_HOST / "
            f"CHROMADB_PORT to point at a running instance."
        )

    client = ChromaClient(host, port)

    # don't cache dead client
    client.heartbeat()
    _client = client
    logger.info(f"ChromaDB connected: {host}:{port}")
    return client


def reachable() -> bool:
    """TCP probe of ChromaDB, for System Review re-checks."""
    return _port_open(os.getenv("CHROMADB_HOST", "localhost"), int(os.getenv("CHROMADB_PORT", "8100")))


def reset_client():
    """Next call connects anew; collections already handed out keep their pool."""
    global _client
    _client = None

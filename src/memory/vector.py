"""ChromaDB vector store for memories."""

import logging
import threading
import time
from typing import Callable, List, Dict, Optional

from src.models.embedding_lanes import (
    LANE_CUSTOM, LANE_FASTEMBED, build_embedding_lanes, collection_name, dedupe_results, encode_query, lane_count,
    similarity,
)

logger = logging.getLogger(__name__)


class MemoryVectorStore:
    """Vector index over memories for semantic retrieval."""

    COLLECTION_NAME = "odysseus_memories"
    _initialized = True
    _on_ready = None
    _failed_at = 0.0

    def __init__(self, data_dir: str, embedding_model=None, lazy: bool = False,
                 on_ready: Optional[Callable[["MemoryVectorStore"], None]] = None):
        self._model = embedding_model
        self._collection = None
        self._lanes = []
        self._healthy = False
        self._init_lock = threading.Lock()
        self._initialized = False
        self._on_ready = on_ready

        if not lazy:
            self.ensure_ready()

    @property
    def initialized(self) -> bool:
        """Connection attempted (never triggers it)."""
        return self._initialized

    @property
    def enabled(self) -> bool:
        """memory_vectors setting."""
        from src.models.vector_switches import memory_vectors_enabled
        return memory_vectors_enabled()

    def ensure_ready(self) -> bool:
        # off = never connect; keyword matching instead.
        if not self.enabled:
            return False
        if self._initialized and not self._reconnect_due():
            return self._healthy
        with self._init_lock:
            if not self._initialized or self._reconnect_due():
                self._initialize()
                self._initialized = True
                self._failed_at = 0.0 if self._healthy else time.monotonic()
                if self._healthy and self._on_ready is not None:
                    try:
                        self._on_ready(self)
                    except Exception as e:
                        logger.warning("MemoryVectorStore on_ready failed: %s", e)
        return self._healthy

    def _reconnect_due(self) -> bool:
        from src.constants import CHROMA_RECONNECT_SECONDS
        return bool(self._failed_at) and time.monotonic() - self._failed_at >= CHROMA_RECONNECT_SECONDS

    def _initialize(self):
        try:
            self._lanes = build_embedding_lanes(self.COLLECTION_NAME)
            if not self._lanes:
                raise RuntimeError("No embedding lanes available")

            self._healthy = True
            self._collection = next(
                (lane.collection for lane in self._lanes if lane.name == LANE_FASTEMBED),
                self._lanes[0].collection,
            )
            logger.info(
                "MemoryVectorStore ready (lanes=%s entries=%s)",
                [lane.name for lane in self._lanes],
                lane_count(self._lanes),
            )

        except Exception as e:
            logger.error(f"MemoryVectorStore init failed: {e}")

    @property
    def healthy(self) -> bool:
        return self.ensure_ready()

    def _embed(self, texts: List[str]) -> List[List[float]]:
        if not self._lanes:
            return []
        return self._lanes[0].encode(texts)

    @property
    def embedding_model(self) -> str:
        """Model behind ``embed`` (score calibration)."""
        return str(getattr(self._lanes[0], "model", "") or "") if self._lanes else ""

    def embed(self, texts: List[str]) -> List[List[float]]:
        """Unit vectors for ``texts``, no store write; [] when unhealthy."""
        if not self.healthy or not texts:
            return []
        return self._embed(list(texts))

    def count(self) -> int:
        if not self.healthy:
            return 0
        return lane_count(self._lanes)

    def _lane_sizes(self):
        """(lane, count) per lane, one count call each."""
        return [(lane, lane.count()) for lane in self._lanes]

    def _collections_for_delete(self):
        collections = []
        seen = set()

        def add(collection) -> None:
            if collection is None:
                return
            key = getattr(collection, "name", None) or id(collection)
            if key in seen:
                return
            seen.add(key)
            collections.append(collection)

        for lane in self._lanes:
            add(lane.collection)

        try:
            from src.models.chroma_client import get_chroma_client

            client = get_chroma_client()
            for lane_name in (LANE_CUSTOM, LANE_FASTEMBED):
                try:
                    add(client.get_collection(collection_name(self.COLLECTION_NAME, lane_name)))
                except Exception:
                    pass
        except Exception:
            pass

        return collections

    def add(self, memory_id: str, text: str):
        """Index one memory."""
        if not self.healthy:
            return
        for lane in self._lanes:
            try:
                existing = lane.collection.get(ids=[memory_id])
                if existing["ids"]:
                    continue
                lane.collection.add(
                    ids=[memory_id],
                    embeddings=lane.encode([text]),
                    documents=[text],
                    metadatas=[{"source": "memory"}],
                )
            except Exception as e:
                logger.warning("memory add failed in %s lane for %s: %s", lane.name, memory_id, e)

    def remove(self, memory_id: str):
        """Remove memory. O(1), no rebuild."""
        if not self.healthy:
            return
        for collection in self._collections_for_delete():
            try:
                collection.delete(ids=[memory_id])
            except Exception as e:
                logger.warning(f"memory remove {memory_id}: {e}")

    def search(self, query: str, k: int = 8) -> List[Dict]:
        """Top memory IDs by similarity: [{"memory_id", "score"}]."""
        if not self.healthy:
            return []

        out = []
        lane_priority = {LANE_CUSTOM: 0, LANE_FASTEMBED: 1}
        for lane, size in self._lane_sizes():
            try:
                if size == 0:
                    continue
                results = lane.collection.query(
                    query_embeddings=encode_query(lane, [query]),
                    n_results=min(k, size),
                    include=["distances"],
                )
                for idx, mid in enumerate(results["ids"][0]):
                    distance = results["distances"][0][idx]
                    out.append({
                        "memory_id": mid,
                        "score": round(similarity(lane, distance), 4),
                        "embedding_lane": lane.name,
                    })
            except Exception as e:
                logger.warning("memory search failed in %s lane: %s", lane.name, e)
        out.sort(key=lambda row: (-row["score"], lane_priority.get(row["embedding_lane"], 99)))
        return dedupe_results(out, id_key="memory_id", limit=k)

    def find_similar(self, text: str, threshold: float = 0.92) -> Optional[str]:
        """memory_id of near-duplicate, else None."""
        if not self.healthy:
            return None

        for lane, size in self._lane_sizes():
            try:
                if size == 0:
                    continue
                results = lane.collection.query(
                    query_embeddings=lane.encode([text]),
                    n_results=1,
                    include=["distances"],
                )
                if results["ids"][0]:
                    distance = results["distances"][0][0]
                    if similarity(lane, distance) >= threshold:
                        return results["ids"][0][0]
            except Exception as e:
                logger.warning("memory similarity search failed in %s lane: %s", lane.name, e)
        return None

    def rebuild(self, memories: List[Dict]):
        """Rebuild whole index; entries need 'id' and 'text'."""
        if not self.healthy:
            return

        from src.models.chroma_client import get_chroma_client

        client = get_chroma_client()
        lane_names = [
            collection_name(self.COLLECTION_NAME, LANE_CUSTOM),
            collection_name(self.COLLECTION_NAME, LANE_FASTEMBED),
        ]
        for name in lane_names:
            try:
                client.delete_collection(name)
            except Exception:
                pass
        self._lanes = build_embedding_lanes(self.COLLECTION_NAME)
        self._collection = next(
            (lane.collection for lane in self._lanes if lane.name == LANE_FASTEMBED),
            self._lanes[0].collection if self._lanes else None,
        )

        texts = []
        ids = []
        for mem in memories:
            text = mem.get("text", "").strip()
            mid = mem.get("id", "")
            if text and mid:
                texts.append(text)
                ids.append(mid)

        if texts:
            failed_lanes = set()
            for i in range(0, len(texts), 100):
                batch_texts = texts[i:i + 100]
                batch_ids = ids[i:i + 100]
                for lane in self._lanes:
                    if lane.name in failed_lanes:
                        continue
                    try:
                        lane.collection.add(
                            ids=batch_ids,
                            embeddings=lane.encode(batch_texts),
                            documents=batch_texts,
                            metadatas=[{"source": "memory"}] * len(batch_ids),
                        )
                    except Exception as e:
                        failed_lanes.add(lane.name)
                        logger.warning("memory rebuild failed in %s lane: %s", lane.name, e)

        logger.info(f"MemoryVectorStore rebuilt with {len(ids)} entries across {len(self._lanes)} lanes")

    def in_sync(self, memories: List[Dict]) -> bool:
        """Index holds exactly these memories (id -> text)."""
        if not self.healthy or self._collection is None:
            return False
        want = {}
        for mem in memories:
            text = str(mem.get("text", "") or "").strip()
            mid = mem.get("id", "")
            if text and mid:
                want[mid] = text
        try:
            got = self._collection.get(include=["documents"])
        except Exception:
            return False
        have = dict(zip(got.get("ids") or [], got.get("documents") or []))
        return have == want

    def get_stats(self) -> Dict:
        return {
            "healthy": self.healthy,
            "count": self.count(),
            "lanes": [lane.stats() for lane in self._lanes],
        }

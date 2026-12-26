"""Diagnostics routes: services, models, DB stats.

No upstream /api/test/* debug endpoints."""

from core.off_loop import off_loop
import asyncio
import logging
import os
from typing import Dict, Any

from fastapi import APIRouter, HTTPException, Request

from src.constants import DATA_DIR
from core.middleware import require_admin

logger = logging.getLogger(__name__)


def setup_diagnostics_routes(memory_vector=None) -> APIRouter:
    router = APIRouter(tags=["diagnostics"])

    @router.get("/api/diagnostics/services")
    async def get_service_health(request: Request) -> Dict[str, Any]:
        """Degraded-state report: ChromaDB, SearXNG, email, endpoints.
        Non-intrusive probes; safe to poll."""
        require_admin(request)
        from src.app.service_health import collect_service_health
        return await collect_service_health(memory_vector)

    @router.get("/api/diagnostics/webexplorer")
    async def get_webexplorer_health(request: Request) -> Dict[str, Any]:
        """page-reader status line; fetches no page."""
        require_admin(request)
        import asyncio
        from src.app.service_health import webexplorer_health
        from src.settings.store import load_settings
        return await asyncio.to_thread(webexplorer_health, load_settings())

    @router.get("/api/diagnostics/models")
    async def get_model_memory(request: Request) -> Dict[str, Any]:
        """Loaded local models + RSS. Verifies shared fastembed (one TextEmbedding / InferenceSession per model),
        whisper idle unload."""
        require_admin(request)
        import asyncio
        from src.models.cache import live_model_counts
        from src.models import prompt_cache_stats
        out = await asyncio.to_thread(live_model_counts)
        out["prompt_cache"] = prompt_cache_stats.snapshot()
        return out

    @router.get("/api/diagnostics/prompt-cache")
    async def get_prompt_cache(request: Request) -> Dict[str, Any]:
        """Local hosts' prompt-cache reuse only (cheap; no object walk)."""
        require_admin(request)
        from src.models import prompt_cache_stats
        return {"prompt_cache": prompt_cache_stats.snapshot()}

    @router.get("/api/diagnostics/agent-time")
    async def get_agent_time(request: Request, hours: float = 24, run: str = "", chat: str = "",
                             runs: int = 10) -> Dict[str, Any]:
        """Where agent wall time goes (src/agent/time_report.py)."""
        require_admin(request)
        from src.models import time_ledger
        from src.agent.time_report import report_from_path
        hours = max(0.1, min(float(hours), 24.0 * 90))
        await asyncio.to_thread(time_ledger.flush)
        rep = await asyncio.to_thread(report_from_path, time_ledger.db_path(), hours=hours,
                                      run_id=run or None, chat_id=chat or None,
                                      runs_limit=max(1, min(int(runs), 100)))
        rep["enabled"] = time_ledger.enabled()
        return rep

    @router.get("/api/diagnostics/logs")
    @off_loop
    async def get_diagnostics_logs(request: Request, limit: int = 200) -> Dict[str, Any]:
        require_admin(request)
        limit = max(1, min(limit, 1000))
        try:
            log_file = os.path.join(DATA_DIR, "logs", "app.log")
            if not os.path.exists(log_file):
                return {"status": "success", "logs": []}

            with open(log_file, "r", encoding="utf-8", errors="ignore") as f:
                lines = f.readlines()

            tail_lines = lines[-limit:] if len(lines) > limit else lines
            tail_lines = [line.rstrip('\r\n') for line in tail_lines]

            return {
                "status": "success",
                "logs": tail_lines
            }
        except Exception as e:
            logger.error(f"Diagnostics logs retrieval error: {e}")
            raise HTTPException(500, f"Failed to retrieve logs: {str(e)}")

    @router.get("/api/db/stats")
    async def get_database_stats(request: Request) -> Dict[str, Any]:
        require_admin(request)
        try:
            from core.database import get_detailed_stats
            return get_detailed_stats()
        except Exception as e:
            logger.error(f"DB stats error: {e}")
            raise HTTPException(500, "Failed to retrieve database statistics")

    return router

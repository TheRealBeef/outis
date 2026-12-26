"""Wizard definitions, automation starters, chat wizard state (owner-scoped; src/settings/wizards.py)."""
from typing import Any, Dict, Optional

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel

from core.deps import owner_of


class WizardStateBody(BaseModel):
    session_id: str
    wizard_id: str = "automation"
    active: bool = True
    starter: Optional[str] = None
    answers: Optional[Dict[str, Any]] = None


def setup_wizard_routes():
    router = APIRouter(prefix="/api/wizards", tags=["wizards"])

    @router.get("")
    async def list_wizards():
        from src.settings import wizards
        ov = wizards.overrides()
        return {"wizards": [wizards.public(d, ov) for d in wizards.definitions()]}

    @router.get("/automation-starters")
    async def automation_starters():
        from src.automations import starters
        return starters.catalogue()

    @router.get("/state")
    async def get_state(request: Request, session_id: str = Query(...)):
        from src.settings import wizards
        return wizards.public_state(wizards.state(owner_of(request, empty=""), session_id))

    @router.post("/state")
    async def set_state(body: WizardStateBody, request: Request):
        from src.settings import wizards
        owner = owner_of(request, empty="")
        if not body.active:
            if not wizards.stop(owner, body.session_id):
                raise HTTPException(404, "Chat not found")
            return {"active": False}
        defn = wizards.get(body.wizard_id)
        if defn is None or defn.get("runs_in") != "chat" or not defn.get("available", True):
            raise HTTPException(404, "No such chat wizard")
        st = wizards.start(owner, body.session_id, body.wizard_id, starter=body.starter, answers=body.answers)
        if st is None:
            raise HTTPException(404, "Chat or starter not found")
        return wizards.public_state(st)

    @router.get("/{wizard_id}")
    async def get_wizard(wizard_id: str):
        from src.settings import wizards
        defn = wizards.get(wizard_id)
        if defn is None:
            raise HTTPException(404, "No such wizard")
        return wizards.public(defn, wizards.overrides())

    return router

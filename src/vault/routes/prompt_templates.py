"""Vault prompt templates (src/vault/prompt_templates.py): list, fill, save. Fill only returns composer text;
nothing sent."""
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel

from src.vault import prompt_templates, history as vault_history, store as vault_store
from core.deps import owner_of


class FillBody(BaseModel):
    name: str
    args: str = ""
    selection: str = ""
    date: Optional[str] = None


class SaveBody(BaseModel):
    title: str
    text: str
    description: str = ""


def setup_prompt_template_routes():
    router = APIRouter(prefix="/api/vault/templates", tags=["vault"],
                       dependencies=[Depends(vault_history.as_user)])

    @router.get("")
    def list_templates(request: Request):
        return {"templates": prompt_templates.list_templates(owner_of(request)),
                "folder": prompt_templates.folder()}

    @router.post("/fill")
    def fill(request: Request, body: FillBody):
        try:
            return prompt_templates.fill(owner_of(request), body.name, body.args[:2000],
                                         selection=body.selection[:20000], today=body.date)
        except vault_store.VaultError as exc:
            raise HTTPException(404 if str(exc).startswith("No prompt template") else 400, str(exc))

    @router.post("")
    def save(request: Request, body: SaveBody):
        owner = owner_of(request)
        vault_store.owner_root(owner, create=True)
        try:
            return {"template": prompt_templates.save_template(owner, body.title, body.text[:20000],
                                                               description=body.description)}
        except vault_store.VaultError as exc:
            raise HTTPException(400, str(exc))

    return router

"""FastAPI service.

    uvicorn redline.api:app --port 8000   (uvicorn is not bundled; tests use TestClient)
"""
from __future__ import annotations

from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field

from . import __version__
from .pipeline import compare_texts
from .playbook import PERSPECTIVES, PLAYBOOK
from .report import render_html

app = FastAPI(title="Contract Redline Diff", version=__version__,
              description="Clause-aligned contract comparison. Automated review aid, not legal advice.")

MAX_CHARS = 500_000


class CompareRequest(BaseModel):
    old_text: str = Field(..., min_length=1)
    new_text: str = Field(..., min_length=1)
    title: str = "Contract comparison"
    perspective: str = "customer"
    threshold: float = Field(0.30, ge=0.0, le=1.0)
    include_unchanged: bool = False


def _run(req: CompareRequest):
    if req.perspective not in PERSPECTIVES:
        raise HTTPException(422, f"perspective must be one of {list(PERSPECTIVES)}")
    if len(req.old_text) > MAX_CHARS or len(req.new_text) > MAX_CHARS:
        raise HTTPException(413, "document too large")
    return compare_texts(req.old_text, req.new_text, title=req.title,
                         perspective=req.perspective, threshold=req.threshold)


@app.get("/health")
def health():
    return {"status": "ok", "version": __version__}


@app.get("/playbook")
def playbook():
    return [r.to_dict() for r in PLAYBOOK]


@app.post("/compare")
def compare(req: CompareRequest):
    return _run(req).to_dict(include_unchanged=req.include_unchanged)


@app.post("/compare/html", response_class=HTMLResponse)
def compare_html(req: CompareRequest):
    return HTMLResponse(render_html(_run(req)))

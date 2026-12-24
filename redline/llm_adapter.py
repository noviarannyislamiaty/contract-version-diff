"""OPTIONAL LLM summary adapter.

STATUS: the HTTP adapter below is UNTESTED against any real API. Only the
prompt builder and the injectable ``completion_fn`` path are covered by
tests (with a fake function). The offline summary in ``summary.py`` is the
default and is what the demo outputs use.

The HTTP adapter speaks the widely used "chat completions" JSON shape and is
configured only by environment variables (no provider hard-coded):
    REDLINE_LLM_BASE_URL   e.g. https://your-gateway.example/v1
    REDLINE_LLM_API_KEY
    REDLINE_LLM_MODEL
"""
from __future__ import annotations

import json
import os
from typing import Callable

from .classify import ClauseChange
from .summary import offline_summary, ranked

SYSTEM_PROMPT = (
    "You are assisting a contracts reviewer. Summarise only the changes listed. "
    "Do not invent clauses or numbers. End with: 'Not legal advice.'"
)


def build_prompt(changes: list[ClauseChange], perspective: str = "customer", top_n: int = 10) -> str:
    items = []
    for ch in ranked(changes)[:top_n]:
        items.append({
            "clause": ch.label,
            "type": ch.change_type,
            "materiality": ch.materiality_level,
            "flags": [h.evidence for h in ch.rule_hits],
            "inserted": ch.inserted_text()[:400],
            "deleted": ch.deleted_text()[:400],
        })
    return (f"Perspective: {perspective}.\nWrite a concise change summary (max 8 bullets) "
            f"for these clause changes:\n{json.dumps(items, indent=1, ensure_ascii=False)}")


def llm_summary(changes: list[ClauseChange], completion_fn: Callable[[str, str], str] | None = None,
                perspective: str = "customer", title: str = "Contract comparison") -> dict:
    """Summarise with ``completion_fn(system, prompt) -> str``; falls back to the
    offline summary if no function is given or the call raises."""
    base = offline_summary(changes, title=title, perspective=perspective)
    if completion_fn is None:
        return base
    try:
        text = completion_fn(SYSTEM_PROMPT, build_prompt(changes, perspective))
    except Exception as exc:  # noqa: BLE001 - any failure falls back
        base["llm_error"] = str(exc)
        return base
    out = dict(base)
    out["text"] = text.strip()
    out["generator"] = "llm"
    return out


def http_completion_fn_from_env() -> Callable[[str, str], str] | None:  # pragma: no cover - UNTESTED
    """Build a completion function from env vars; returns None if unset. UNTESTED."""
    base_url = os.environ.get("REDLINE_LLM_BASE_URL")
    key = os.environ.get("REDLINE_LLM_API_KEY")
    model = os.environ.get("REDLINE_LLM_MODEL")
    if not (base_url and key and model):
        return None

    def _call(system: str, prompt: str) -> str:
        import httpx

        resp = httpx.post(
            base_url.rstrip("/") + "/chat/completions",
            headers={"Authorization": f"Bearer {key}"},
            json={"model": model, "temperature": 0,
                  "messages": [{"role": "system", "content": system},
                               {"role": "user", "content": prompt}]},
            timeout=60,
        )
        resp.raise_for_status()
        return resp.json()["choices"][0]["message"]["content"]

    return _call

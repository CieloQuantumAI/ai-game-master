"""Non-secret config exposed to frontends (never the passcode itself)."""

from __future__ import annotations

from fastapi import APIRouter, Request

from orchestrator.api.schemas import PublicConfigResponse

router = APIRouter(prefix="/config", tags=["config"])


@router.get("", response_model=PublicConfigResponse)
async def get_public_config(request: Request) -> PublicConfigResponse:
    settings = request.app.state.settings
    return PublicConfigResponse(transcripts_enabled=settings.transcripts_enabled)

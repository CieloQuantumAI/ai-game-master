from __future__ import annotations

from fastapi import APIRouter, Request

router = APIRouter(prefix="/rooms", tags=["rooms"])


@router.get("", response_model=list[str])
async def list_rooms(request: Request) -> list[str]:
    manager = request.app.state.session_manager
    return manager.list_room_ids()

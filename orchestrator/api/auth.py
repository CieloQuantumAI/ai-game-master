"""Staff dashboard passcode check.

This is deliberately a simple shared-passcode gate, not a real auth system --
the staff dashboard runs on a tablet on the same isolated local network as
everything else (see docs/hardware-install.md), and the goal is "keep a
curious guest from opening the tablet's browser and pressing buttons," not
resisting a network-level attacker. See DECISIONS.md.
"""

from __future__ import annotations

import secrets

from fastapi import APIRouter, HTTPException, Request

from orchestrator.api.schemas import StaffVerifyRequest

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/staff/verify", status_code=204)
async def verify_staff_passcode(body: StaffVerifyRequest, request: Request) -> None:
    settings = request.app.state.settings
    if not secrets.compare_digest(body.passcode, settings.staff_passcode):
        raise HTTPException(status_code=401, detail="incorrect passcode")

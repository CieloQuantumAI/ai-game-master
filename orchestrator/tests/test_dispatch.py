from __future__ import annotations

import pytest

from orchestrator.config import Settings
from orchestrator.dispatch import (
    LiveKitNotConfigured,
    create_room_and_dispatch_agent,
    mint_kiosk_token,
    room_name_for_session,
)


def test_room_name_is_stable_and_namespaced():
    assert room_name_for_session("abc-123") == "holmes-abc-123"


async def test_create_room_requires_livekit_configured():
    settings = Settings(livekit_url="", livekit_api_key="", livekit_api_secret="")
    with pytest.raises(LiveKitNotConfigured):
        await create_room_and_dispatch_agent(settings, "sess-1")


def test_mint_token_requires_livekit_configured():
    settings = Settings(livekit_url="", livekit_api_key="", livekit_api_secret="")
    with pytest.raises(LiveKitNotConfigured):
        mint_kiosk_token(settings, "sess-1")


def test_mint_token_produces_a_jwt_when_configured():
    settings = Settings(
        livekit_url="wss://example.livekit.cloud",
        livekit_api_key="key123",
        livekit_api_secret="a-test-secret-that-is-long-enough-1234567890",
    )
    token = mint_kiosk_token(settings, "sess-1")
    assert isinstance(token, str)
    assert token.count(".") == 2  # header.payload.signature

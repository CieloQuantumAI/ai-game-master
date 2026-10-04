"""Env-driven STT/LLM/TTS/noise-cancellation factory.

Keeping provider selection here (rather than hardcoded in agent.py) is what lets
a room owner plug in their own designed/cloned voice via .env.local alone, with
no code changes. See DECISIONS.md for why there's no hardcoded default voice ID.
"""

from __future__ import annotations

import logging
import os

from livekit import rtc
from livekit.agents import inference
from livekit.agents.llm import LLM
from livekit.agents.stt import STT
from livekit.agents.tts import TTS

logger = logging.getLogger("holmes-agent.providers")


def build_stt() -> STT:
    model = os.environ.get("HOLMES_STT_MODEL", "deepgram/nova-3")
    language = os.environ.get("HOLMES_STT_LANGUAGE", "en")
    return inference.STT(model, language=language)


def build_llm() -> LLM:
    model = os.environ.get("HOLMES_LLM_MODEL", "openai/gpt-4.1-mini")
    return inference.LLM(model)


def build_tts() -> TTS:
    mode = os.environ.get("HOLMES_TTS_MODE", "inference").strip().lower()
    voice_id = os.environ.get("HOLMES_TTS_VOICE_ID", "").strip()

    if mode == "inference":
        model = os.environ.get("HOLMES_TTS_MODEL", "cartesia/sonic-3")
        if not voice_id:
            logger.warning(
                "HOLMES_TTS_VOICE_ID is not set; falling back to %s's default voice. "
                "Design or clone a voice and set HOLMES_TTS_VOICE_ID before going live "
                "(see docs/handoff-checklist.md).",
                model,
            )
            return inference.TTS(model)
        return inference.TTS(model, voice=voice_id)

    if mode == "plugin":
        plugin = os.environ.get("HOLMES_TTS_PLUGIN", "elevenlabs").strip().lower()
        return _build_plugin_tts(plugin, voice_id)

    raise ValueError(f"Unknown HOLMES_TTS_MODE: {mode!r} (expected 'inference' or 'plugin')")


def _build_plugin_tts(plugin: str, voice_id: str) -> TTS:
    if plugin == "elevenlabs":
        try:
            from livekit.plugins import elevenlabs
        except ImportError as exc:
            raise RuntimeError(
                "HOLMES_TTS_PLUGIN=elevenlabs requires the extra: `uv sync --extra elevenlabs`"
            ) from exc
        if not voice_id:
            logger.warning("HOLMES_TTS_VOICE_ID is not set; using ElevenLabs' default voice.")
            return elevenlabs.TTS()
        return elevenlabs.TTS(voice_id=voice_id)

    if plugin == "cartesia":
        try:
            from livekit.plugins import cartesia
        except ImportError as exc:
            raise RuntimeError(
                "HOLMES_TTS_PLUGIN=cartesia requires the extra: `uv sync --extra cartesia`"
            ) from exc
        if not voice_id:
            logger.warning("HOLMES_TTS_VOICE_ID is not set; using Cartesia's default voice.")
            return cartesia.TTS()
        return cartesia.TTS(voice=voice_id)

    if plugin == "openai":
        try:
            from livekit.plugins import openai as openai_plugin
        except ImportError as exc:
            raise RuntimeError(
                "HOLMES_TTS_PLUGIN=openai requires the extra: `uv sync --extra openai`"
            ) from exc
        if not voice_id:
            logger.warning("HOLMES_TTS_VOICE_ID is not set; using OpenAI's default voice.")
            return openai_plugin.TTS()
        return openai_plugin.TTS(voice=voice_id)

    raise ValueError(f"Unknown HOLMES_TTS_PLUGIN: {plugin!r}")


def build_noise_cancellation() -> rtc.NoiseCancellationOptions | None:
    """Returns a RoomInputOptions-compatible noise cancellation filter, or None.

    Default BVC (background voice cancellation) isolates the primary speaker from
    the rest of a noisy group room. Set HOLMES_NOISE_CANCELLATION=none to disable
    (e.g. if the kiosk mic is very close-talk and the room is unusually quiet).
    """
    mode = os.environ.get("HOLMES_NOISE_CANCELLATION", "bvc").strip().lower()
    if mode == "none":
        return None

    from livekit.plugins import noise_cancellation

    if mode == "bvc":
        return noise_cancellation.BVC()
    if mode == "bvc_telephony":
        return noise_cancellation.BVCTelephony()
    raise ValueError(f"Unknown HOLMES_NOISE_CANCELLATION: {mode!r} (expected 'bvc', 'bvc_telephony', or 'none')")

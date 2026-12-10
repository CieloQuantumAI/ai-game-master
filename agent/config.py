"""Agent-side settings, loaded independently of orchestrator/config.py.

Deliberately duplicated rather than imported from orchestrator/ -- the agent
process is meant to be deployable on its own (even a different machine from the
orchestrator), talking to it purely over HTTP, so it shouldn't need the
orchestrator package importable at all.
"""

from __future__ import annotations

from pydantic_settings import BaseSettings, SettingsConfigDict


class AgentSettings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(".env.local", ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    holmes_agent_name: str = "holmes"
    orchestrator_base_url: str = "http://localhost:8000"
    transcripts_enabled: bool = False
    nudge_poll_interval_seconds: float = 20.0
    # Snappier than the nudge interval -- staff pressing "mute" to take over
    # should feel close to immediate, not take up to 20s to land.
    mute_poll_interval_seconds: float = 3.0
    # Likewise: staff pressing "send hint now" should feel close to immediate.
    announcement_poll_interval_seconds: float = 3.0

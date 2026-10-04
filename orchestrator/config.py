"""Orchestrator configuration, loaded from the environment / .env.local.

A single Settings object is constructed once (get_settings) and threaded through
the app rather than read from os.environ ad hoc, so tests can override it cleanly.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(".env.local", ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # --- LiveKit (used by dispatch.py from M4 onward) ---
    livekit_url: str = ""
    livekit_api_key: str = ""
    livekit_api_secret: str = ""
    holmes_agent_name: str = "holmes"

    # --- Orchestrator ---
    orchestrator_host: str = "0.0.0.0"
    orchestrator_port: int = 8000
    orchestrator_base_url: str = "http://localhost:8000"
    orchestrator_db_path: Path = REPO_ROOT / "orchestrator" / "data" / "holmes.sqlite3"
    rooms_dir: Path = REPO_ROOT / "rooms"
    # The kiosk/staff WebSocket connectivity signal depends on *some* traffic
    # arriving periodically even when nothing game-related is happening.
    ws_heartbeat_seconds: float = 5.0

    # --- MQTT ---
    # Off by default so tests/dev-without-hardware don't spend the process
    # lifetime retrying a broker connection that was never going to exist;
    # docker-compose's orchestrator service and the real deployment turn it on.
    mqtt_enabled: bool = False
    mqtt_host: str = "localhost"
    mqtt_port: int = 1883
    mqtt_username: str = ""
    mqtt_password: str = ""
    mqtt_presence_topic: str = "holmes/presence"
    mqtt_button_topic: str = "holmes/button"
    presence_debounce_seconds: float = 3.0

    # --- Game defaults (room JSON may override per-room/per-puzzle) ---
    default_min_seconds_between_hints: int = 45
    default_nudge_after_seconds: int = 180

    # --- Staff dashboard ---
    staff_passcode: str = "change-me-221b"

    # --- Privacy ---
    transcripts_enabled: bool = False
    transcript_retention_days: int = 7
    # How often the retention purge job runs. Hourly is plenty given retention
    # is measured in days; no reason to hammer SQLite more often than that.
    transcript_purge_interval_seconds: float = 60 * 60


@lru_cache
def get_settings() -> Settings:
    return Settings()

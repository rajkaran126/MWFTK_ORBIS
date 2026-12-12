"""Application configuration loaded from environment variables / .env."""
from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parents[3]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=REPO_ROOT / ".env", env_file_encoding="utf-8", extra="ignore"
    )

    vyoma_env: str = "development"
    vyoma_host: str = "0.0.0.0"
    vyoma_port: int = 8000
    vyoma_log_level: str = "INFO"
    vyoma_cors_origins: str = "http://localhost:3000"

    database_url: str = ""
    supabase_url: str = ""
    supabase_service_role_key: str = ""

    vyoma_default_session_id: str = "vyoma-default"
    vyoma_operator_token: str = "change-me"
    vyoma_state_hz: float = 10.0
    vyoma_allow_public_clients: bool = False  # private-network-only by default (LAN demo)
    # Live monitoring (God's Eye View integration)
    vyoma_live_groups: str = "stations,visual,gps-ops,weather,science,geo,iridium-33-debris,cosmos-2251-debris"  # CelesTrak GP groups (incl. two real debris clouds)
    vyoma_gemini_api_key: str = ""  # LLUVIA (Gemini). Server-side only, never sent to a browser
    vyoma_gemini_model: str = "gemini-3.5-flash-lite"
    vyoma_groq_api_key: str = ""  # LLUVIA fallback (Groq, OpenAI-compatible API). Server-side only
    vyoma_groq_model: str = "openai/gpt-oss-120b"
    vyoma_openrouter_api_key: str = ""
    vyoma_openrouter_model: str = "nvidia/nemotron-3-ultra-550b-a55b:free"
    vyoma_link_store: str = "data/cache/link/paired_devices.json"  # saved pairings, relative to the repo; empty = keep in memory only
    vyoma_link_required: bool = True  # Mission Link pairing for the simulator / ground-station roles (tests: false)
    vyoma_default_mode: str = "live_monitoring"  # the simulator is a live collision monitor; tests use "simulation"
    vyoma_live_autoload: bool = True          # load the catalogue at startup (tests turn this off: no provider calls)
    vyoma_live_state_hz: float = 1.0          # SGP4 estimate broadcast rate (clients interpolate between samples)
    vyoma_iss_telemetry_enabled: bool = False  # NASA ISSLive publishes no terms of use: opt-in only
    # Space-Track.org (public CDMs, class cdm_public). Credentials only in .env, never in code or the browser.
    spacetrack_identity: str = ""
    spacetrack_password: str = ""
    spacetrack_cdm_days: int = 3  # how many days of recently created public CDMs to fetch
    # Ground observer used for pass prediction (example default: ISRO ISTRAC, Bengaluru — configurable)
    vyoma_ground_station_name: str = "ISTRAC Bengaluru (example)"
    vyoma_ground_station_lat: float = 13.034
    vyoma_ground_station_lon: float = 77.512

    @property
    def operator_token_is_default(self) -> bool:
        return self.vyoma_operator_token in ("", "change-me")  # authoritative state broadcast rate (5-15 Hz target)

    @property
    def spacetrack_configured(self) -> bool:
        return bool(self.spacetrack_identity and self.spacetrack_password)

    @property
    def cors_origins(self) -> list[str]:
        return [o.strip() for o in self.vyoma_cors_origins.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()

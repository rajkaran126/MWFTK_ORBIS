import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

# Tests never contact CelesTrak or NASA: live data comes from mocked providers.
os.environ.setdefault("ORBIS_LIVE_AUTOLOAD", "false")
os.environ.setdefault("ORBIS_ISS_TELEMETRY_ENABLED", "false")
os.environ.setdefault("ORBIS_DEFAULT_MODE", "simulation")
os.environ.setdefault("ORBIS_LINK_REQUIRED", "false")
os.environ.setdefault("ORBIS_OPERATOR_TOKEN", "test-operator-token")
os.environ["ORBIS_GEMINI_API_KEY"] = ""  # tests never call the real Gemini API
os.environ["ORBIS_GROQ_API_KEY"] = ""  # nor the real Groq API (LLUVIA fallback)
os.environ["SPACETRACK_IDENTITY"] = ""  # nor Space-Track
os.environ["SPACETRACK_PASSWORD"] = ""
os.environ["ORBIS_OPENROUTER_API_KEY"] = ""  # nor OpenRouter
os.environ["SUPABASE_URL"] = ""  # nor Supabase
os.environ["SUPABASE_SERVICE_ROLE_KEY"] = ""
os.environ["ORBIS_LINK_STORE"] = ""  # tests pair fake devices: never overwrite the real saved pairings


# The app ships no made-up scenarios. These fixtures (the former Scenarios A/B/C) exist only to test the engine.
from app.simulation.scenarios import SCENARIOS, SYNTHETIC_COVARIANCE, _build  # noqa: E402

SCENARIOS.update({s.scenario_id: s for s in (
    _build("SYN-A", "Scenario A — close crossing", "high_risk",
           "Potentially dangerous synthetic conjunction: small radial miss, high-speed crossing.",
           miss_km=0.18, crossing_deg=62.0, tca_s=2400.0, sec_name="Spent upper stage (synthetic)",
           covariance=SYNTHETIC_COVARIANCE,
           notes=["Synthetic covariance and object sizes supplied, so a 2-D collision probability is computed."]),
    _build("SYN-B", "Scenario B — distant pass", "low_risk",
           "Low-risk synthetic conjunction: comfortable separation, monitoring only.",
           miss_km=9.5, crossing_deg=48.0, tca_s=2400.0, sec_name="Spent upper stage (synthetic)",
           covariance=SYNTHETIC_COVARIANCE),
    _build("SYN-C", "Scenario C — incomplete information", "uncertain_risk",
           "Synthetic conjunction with no covariance information available: assessment uncertain.",
           miss_km=1.4, crossing_deg=55.0, tca_s=2400.0, sec_name="Unidentified object (synthetic)",
           notes=["No covariance provided — collision probability cannot be computed."]),
)})

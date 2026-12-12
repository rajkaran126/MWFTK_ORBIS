import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

# Tests never contact CelesTrak or NASA: live data comes from mocked providers.
os.environ.setdefault("VYOMA_LIVE_AUTOLOAD", "false")
os.environ.setdefault("VYOMA_ISS_TELEMETRY_ENABLED", "false")
os.environ.setdefault("VYOMA_DEFAULT_MODE", "simulation")
os.environ.setdefault("VYOMA_LINK_REQUIRED", "false")
os.environ.setdefault("VYOMA_OPERATOR_TOKEN", "test-operator-token")
os.environ["VYOMA_GEMINI_API_KEY"] = ""  # tests never call the real Gemini API
os.environ["VYOMA_GROQ_API_KEY"] = ""  # nor the real Groq API (LLUVIA fallback)
os.environ["SPACETRACK_IDENTITY"] = ""  # nor Space-Track
os.environ["SPACETRACK_PASSWORD"] = ""
os.environ["VYOMA_OPENROUTER_API_KEY"] = ""  # nor OpenRouter
os.environ["SUPABASE_URL"] = ""  # nor Supabase
os.environ["SUPABASE_SERVICE_ROLE_KEY"] = ""
os.environ["VYOMA_LINK_STORE"] = ""  # tests pair fake devices: never overwrite the real saved pairings

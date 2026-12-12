"""Download the public CelesTrak daily space-weather record used to date Kelvins events.

    python scripts/fetch-space-weather.py

Writes data/raw/space_weather/SW-All.csv (source: https://celestrak.org/SpaceData/SW-All.csv).
"""
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from intelligence import config as C  # noqa: E402
from intelligence.preprocessing.dating import SW_URL  # noqa: E402

C.SPACE_WEATHER_CSV.parent.mkdir(parents=True, exist_ok=True)
req = urllib.request.Request(SW_URL, headers={"User-Agent": "orbis-research-client"})
data = urllib.request.urlopen(req, timeout=60).read()
if not data.startswith(b"DATE,"):
    sys.exit("unexpected content from CelesTrak; not saved")
C.SPACE_WEATHER_CSV.write_bytes(data)
print(f"saved {len(data)} bytes to {C.SPACE_WEATHER_CSV}")

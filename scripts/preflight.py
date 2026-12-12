"""VYOMA preflight (Phase 10 step 6): checks to run BEFORE starting the server for a demo.

Usage:
    .\\.venv\\Scripts\\python scripts\\preflight.py            # offline checks only
    .\\.venv\\Scripts\\python scripts\\preflight.py --online   # + CelesTrak reachability and clock skew (HTTP Date)
    .\\.venv\\Scripts\\python scripts\\preflight.py --prod     # + production build present (frontend/dist)
    .\\.venv\\Scripts\\python scripts\\preflight.py --gemini   # + one minimal Gemini call to validate the key (uses quota)

Exit code 0 = no FAIL (WARN allowed), 1 = at least one FAIL. Secrets are never printed.
"""
from __future__ import annotations

import argparse
import email.utils
import json
import os
import shutil
import socket
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OK, WARN, FAIL, SKIP = "OK", "WARN", "FAIL", "SKIP"


def read_env() -> dict[str, str]:
    """Settings as the server will see them: .env file values, overridden by the process environment."""
    env: dict[str, str] = {}
    f = ROOT / ".env"
    if f.exists():
        for line in f.read_text(encoding="utf-8", errors="replace").splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                env[k.strip().upper()] = v.strip().strip('"').strip("'")
    env.update({k.upper(): v for k, v in os.environ.items() if k.upper().startswith(("VYOMA_", "DATABASE_", "SUPABASE_"))})
    return env


def check_python():
    v = sys.version_info
    return (OK if v >= (3, 11) else FAIL), f"Python {v.major}.{v.minor}.{v.micro}" + ("" if v >= (3, 11) else " (need >= 3.11)")


def check_packages():
    missing = []
    for mod in ("fastapi", "uvicorn", "httpx", "sgp4", "numpy", "scipy", "xgboost", "torch", "sklearn", "pydantic_settings"):
        try:
            __import__(mod)
        except Exception:
            missing.append(mod)
    return (FAIL, "missing: " + ", ".join(missing) + " -> pip install -r backend/requirements.txt") if missing else (OK, "backend packages importable")


def check_node():
    node = shutil.which("node")
    if not node:
        return FAIL, "Node.js not found (needed to build/run the frontend)"
    try:
        v = subprocess.run([node, "--version"], capture_output=True, text=True, timeout=10).stdout.strip()
    except Exception as exc:
        return WARN, f"node present but version unknown ({type(exc).__name__})"
    major = int(v.lstrip("v").split(".")[0]) if v.lstrip("v").split(".")[0].isdigit() else 0
    nm = (ROOT / "frontend" / "node_modules").exists()
    if major < 20:
        return FAIL, f"Node {v} (need >= 20)"
    return (OK if nm else WARN), f"Node {v}" + ("" if nm else "; frontend/node_modules missing -> cd frontend; npm install")


def check_env(env):
    if not (ROOT / ".env").exists():
        return WARN, ".env missing (defaults used) -> Copy-Item .env.example .env"
    return OK, ".env present"


def check_operator_token(env):
    t = env.get("VYOMA_OPERATOR_TOKEN", "")
    if t in ("", "change-me"):
        return WARN, "VYOMA_OPERATOR_TOKEN not set: a new one-time token is printed at every server start"
    if len(t) < 12:
        return WARN, f"VYOMA_OPERATOR_TOKEN is short ({len(t)} chars); use >= 12"
    return OK, f"VYOMA_OPERATOR_TOKEN set ({len(t)} chars)"


def check_gemini_key(env):
    k = env.get("VYOMA_GEMINI_API_KEY", "")
    return (OK, "VYOMA_GEMINI_API_KEY set (LLUVIA available)") if k else (WARN, "VYOMA_GEMINI_API_KEY not set: LLUVIA will show 'unavailable'")


def check_link(env):
    req = env.get("VYOMA_LINK_REQUIRED", "true").lower() not in ("0", "false", "no")
    return (OK, "Mission Link pairing required") if req else (WARN, "VYOMA_LINK_REQUIRED=false: any browser can take a role (testing only)")


def check_public(env):
    pub = env.get("VYOMA_ALLOW_PUBLIC_CLIENTS", "false").lower() in ("1", "true", "yes")
    return (WARN, "VYOMA_ALLOW_PUBLIC_CLIENTS=true: non-private networks accepted") if pub else (OK, "private-network clients only")


def check_models():
    reg = ROOT / "intelligence" / "trained_models" / "registry.json"
    if not reg.exists():
        return WARN, "no trained models (collision-intelligence pages show 'unavailable') -> python scripts/train-models.py"
    try:
        r = json.loads(reg.read_text())
        hs = r.get("horizons") or r.get("models") or {}
        return OK, f"model registry present (dataset {r.get('dataset_version', '?')}, {len(hs)} horizon entries)"
    except Exception as exc:
        return FAIL, f"registry.json unreadable ({type(exc).__name__})"


def check_catalogue_cache(env):
    d = ROOT / "data" / "cache" / "celestrak"
    groups = [g.strip() for g in env.get("VYOMA_LIVE_GROUPS", "stations,visual,gps-ops,weather,science,geo,iridium-33-debris,cosmos-2251-debris").split(",") if g.strip()]
    missing, ages = [], []
    for g in groups:
        f = d / f"gp-{g}.json"
        if f.exists():
            ages.append((time.time() - f.stat().st_mtime) / 3600)
        else:
            missing.append(g)
    if len(missing) == len(groups):
        return WARN, "no cached catalogue: the server needs internet at start-up (CelesTrak)"
    oldest = max(ages) if ages else 0
    msg = f"{len(groups) - len(missing)}/{len(groups)} groups cached, oldest {oldest:.1f} h"
    if missing:
        return WARN, msg + f"; not cached: {', '.join(missing)} (fetched at start if online)"
    return (OK if oldest < 72 else WARN), msg + ("" if oldest < 72 else " (elements age; refresh online)")


def port_free(port: int) -> bool:
    """Free = nothing accepts connections on it. (A bind test is unreliable on Windows, where SO_REUSEADDR lets a
    second socket bind over a listening one.)"""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(0.5)
        return s.connect_ex(("127.0.0.1", port)) != 0


def check_ports(prod: bool):
    ports = [3000] if prod else [8000, 3000]
    busy = [p for p in ports if not port_free(p)]
    return (FAIL, f"port(s) in use: {busy} (another VYOMA running? stop it first)") if busy else (OK, f"ports free: {ports}")


def check_dist(prod: bool):
    if not prod:
        return SKIP, "development mode (Vite serves the frontend)"
    idx = ROOT / "frontend" / "dist" / "index.html"
    return (OK, "frontend/dist built") if idx.exists() else (FAIL, "frontend/dist missing -> cd frontend; npm run build")


def check_online():
    try:
        req = urllib.request.Request("https://celestrak.org/NORAD/elements/gp.php?GROUP=stations&FORMAT=json", method="HEAD",
                                     headers={"User-Agent": "VYOMA-preflight"})
        with urllib.request.urlopen(req, timeout=10) as r:
            date = r.headers.get("Date")
        skew = abs(time.time() - email.utils.parsedate_to_datetime(date).timestamp()) if date else None
    except Exception as exc:
        return [("CelesTrak reachable", WARN, f"not reachable ({type(exc).__name__}); cached catalogue will be used"),
                ("Clock skew", SKIP, "needs network")]
    out = [("CelesTrak reachable", OK, "celestrak.org responded")]
    if skew is None:
        out.append(("Clock skew", WARN, "server sent no Date header"))
    else:
        out.append(("Clock skew", OK if skew < 2 else (WARN if skew < 30 else FAIL),
                    f"{skew:.1f} s vs internet time" + ("" if skew < 2 else " -> sync Windows time (Settings > Time > Sync now)")))
    return out


def check_gemini_call(env):
    key, model = env.get("VYOMA_GEMINI_API_KEY", ""), env.get("VYOMA_GEMINI_MODEL", "gemini-2.5-flash")
    if not key:
        return SKIP, "no key"
    body = json.dumps({"contents": [{"role": "user", "parts": [{"text": "Reply with OK."}]}],
                       "generationConfig": {"maxOutputTokens": 5}}).encode()
    req = urllib.request.Request(f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent", data=body,
                                 headers={"Content-Type": "application/json", "x-goog-api-key": key}, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            return (OK, f"Gemini {model} answered") if r.status == 200 else (FAIL, f"HTTP {r.status}")
    except urllib.error.HTTPError as e:
        hint = {400: "bad request (model name?)", 403: "key rejected / API not enabled", 404: f"model '{model}' not found -> set VYOMA_GEMINI_MODEL",
                429: "quota exceeded"}.get(e.code, "")
        return FAIL, f"HTTP {e.code} {hint}".strip()
    except Exception as exc:
        return FAIL, f"unreachable ({type(exc).__name__})"


def run(online: bool, prod: bool, gemini: bool) -> list[tuple[str, str, str]]:
    env = read_env()
    rows = [("Python", *check_python()), ("Backend packages", *check_packages()), ("Node.js", *check_node()),
            (".env", *check_env(env)), ("Operator token", *check_operator_token(env)), ("Gemini key (LLUVIA)", *check_gemini_key(env)),
            ("Mission Link", *check_link(env)), ("Network exposure", *check_public(env)), ("Trained models", *check_models()),
            ("Catalogue cache", *check_catalogue_cache(env)), ("Ports", *check_ports(prod)), ("Production build", *check_dist(prod))]
    if online:
        rows += check_online()
    if gemini:
        rows.append(("Gemini API call", *check_gemini_call(env)))
    return rows


def main() -> int:
    ap = argparse.ArgumentParser(description="VYOMA preflight")
    ap.add_argument("--online", action="store_true", help="check CelesTrak reachability and clock skew")
    ap.add_argument("--prod", action="store_true", help="production mode (single port 3000, built frontend)")
    ap.add_argument("--gemini", action="store_true", help="make one minimal Gemini call to validate the key")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()
    rows = run(a.online, a.prod, a.gemini)
    if a.json:
        print(json.dumps([{"check": c, "status": s, "detail": d} for c, s, d in rows], indent=2))
    else:
        print("\nVYOMA preflight\n")
        for c, s, d in rows:
            print(f"  [{s:4}] {c:22} {d}")
        n = {k: sum(1 for _, s, _ in rows if s == k) for k in (OK, WARN, FAIL)}
        print(f"\n  {n[OK]} ok, {n[WARN]} warning(s), {n[FAIL]} failure(s): " + ("NOT READY" if n[FAIL] else "READY TO START") + "\n")
    return 1 if any(s == FAIL for _, s, _ in rows) else 0


if __name__ == "__main__":
    sys.exit(main())

import asyncio
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.core.network import PrivateNetworkOnly
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.api.intelligence import router as intelligence_router
from app.api.live import router as live_router
from app.api.system import router as system_router
from app.prediction.service import get_service
from app.core.config import REPO_ROOT, get_settings
from app.core.logging import configure_logging, get_logger
from app.sessions.manager import SessionManager
from app.websocket.mission import Hub, link_watchdog, router as ws_router, simulation_loop
from app.api.link import router as link_router
from app.api.reports import router as reports_router

settings = get_settings()
configure_logging(settings.orbis_log_level)
log = get_logger("main")


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.sessions = SessionManager(settings.orbis_default_session_id)
    app.state.hub = Hub()
    from app.link.manager import MissionLink
    op_token = settings.orbis_operator_token
    if settings.operator_token_is_default:
        import secrets
        op_token = secrets.token_urlsafe(9)  # never accept the placeholder: a one-time token for this run
        settings.orbis_operator_token = op_token  # one token for every check (link, agent actions, manoeuvre approval)
        print(f"\n  ORBIS Mission Link: operator token for this run = {op_token}\n  (set ORBIS_OPERATOR_TOKEN in .env to fix it)\n", flush=True)
    app.state.link = MissionLink(op_token, settings.orbis_link_required,
                                 store=REPO_ROOT / settings.orbis_link_store if settings.orbis_link_store else None)
    from app.agent.lluvia import Lluvia
    app.state.lluvia = Lluvia(settings.orbis_gemini_api_key, settings.orbis_gemini_model,
                              groq_key=settings.orbis_groq_api_key, groq_model=settings.orbis_groq_model,
                              openrouter_key=settings.orbis_openrouter_api_key, openrouter_model=settings.orbis_openrouter_model)
    app.state.predictions = get_service()  # loads trained models in a background thread
    from app.live.celestrak import CelesTrak
    from app.live.debris import watch_objects
    from app.live.monitor import LiveMonitor
    app.state.live = LiveMonitor(CelesTrak(REPO_ROOT / "data" / "cache" / "celestrak"),
                                 [g.strip() for g in settings.orbis_live_groups.split(",") if g.strip()],
                                 settings.orbis_iss_telemetry_enabled,
                                 watch=watch_objects if settings.spacetrack_configured else None)
    live_load = asyncio.create_task(app.state.live.refresh() if settings.orbis_live_autoload else asyncio.sleep(0))
    for s in app.state.sessions.all():
        s.models_ready = lambda: app.state.predictions.status == "ok"
        s.live_monitor = app.state.live
        if settings.orbis_default_mode in ("simulation", "live_monitoring"):
            s.operating_mode = settings.orbis_default_mode
    from app.database.supabase import persist_loop, restore
    from app.database.connection import get_store
    store = get_store()
    persist = None
    if store.configured:
        await restore(store, app.state.sessions.all())
        persist = asyncio.create_task(persist_loop(store, app.state.sessions.all()))
    loop = asyncio.create_task(simulation_loop(app, settings.orbis_state_hz))
    watchdog = asyncio.create_task(link_watchdog(app))
    log.info("ORBIS backend started", extra={"ctx": {"session": settings.orbis_default_session_id, "state_hz": settings.orbis_state_hz}})
    yield
    loop.cancel()
    watchdog.cancel()
    if persist:
        persist.cancel()
    live_load.cancel()
    await app.state.live.iss.stop()


app = FastAPI(title="ORBIS Mission Server", lifespan=lifespan)
app.add_middleware(PrivateNetworkOnly, allow_public=settings.orbis_allow_public_clients)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.include_router(system_router)
app.include_router(intelligence_router)
app.include_router(live_router)
app.include_router(link_router)
app.include_router(reports_router)
app.include_router(ws_router)

# Production/LAN mode: serve the built frontend from the same origin.
DIST = REPO_ROOT / "frontend" / "dist"
if DIST.exists():
    app.mount("/assets", StaticFiles(directory=DIST / "assets"), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    async def spa(path: str):
        candidate = DIST / path
        if path and candidate.is_file() and Path(candidate).resolve().is_relative_to(DIST):
            return FileResponse(candidate)
        return FileResponse(DIST / "index.html")

"""Session report endpoint (Phase 10 step 5): Markdown or JSON download, Ground Station only when Mission Link is on."""
from datetime import datetime, timezone

from fastapi import APIRouter, Header, HTTPException, Request
from fastapi.responses import Response

from app.reports.session_report import collect, to_json, to_markdown

router = APIRouter(prefix="/api/reports", tags=["reports"])


@router.get("/session")
async def session_report(request: Request, format: str = "md", x_device_token: str | None = Header(default=None)):
    link = request.app.state.link
    if link.required:
        dev = link.devices.get(x_device_token or "")
        if dev is None or dev.role != "ground_station":
            raise HTTPException(403, "reports are available to the paired Ground Station only")
    if format not in ("md", "json"):
        raise HTTPException(422, "format must be 'md' or 'json'")
    s = request.app.state.sessions.default
    monitor = getattr(request.app.state, "live", None)
    d = collect(s, monitor, link.status(s.revision), request.app.state.lluvia.status())
    now = datetime.now(timezone.utc)
    gen = now.strftime("%Y-%m-%dT%H:%M:%SZ")
    stamp = now.strftime("%Y%m%d-%H%M%S")
    s.log("REPORT_EXPORTED", f"Session report exported ({format})")
    if format == "json":
        return Response(to_json(d, gen), media_type="application/json",
                        headers={"Content-Disposition": f'attachment; filename="vyoma-report-{stamp}.json"'})
    return Response(to_markdown(d, gen), media_type="text/markdown; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="vyoma-report-{stamp}.md"'})

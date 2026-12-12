"""Restrict the mission server to private networks (master prompt 14.5).

Pure ASGI middleware, so it covers HTTP *and* WebSocket connections. By default only loopback, RFC 1918 private,
link-local and IPv6 unique-local clients are accepted; anything else gets 403 (HTTP) or a refused handshake (WS).
Set VYOMA_ALLOW_PUBLIC_CLIENTS=true only behind a proper reverse proxy with its own authentication.
"""
import ipaddress
import json

from app.core.logging import get_logger

log = get_logger("network")


def is_private(host: str | None) -> bool:
    if not host:
        return False
    if host in ("testclient", "localhost"):
        return True
    try:
        ip = ipaddress.ip_address(host.split("%")[0])
    except ValueError:
        return False
    if ip.version == 6 and ip.ipv4_mapped:
        ip = ip.ipv4_mapped
    return ip.is_loopback or ip.is_private or ip.is_link_local


class PrivateNetworkOnly:
    def __init__(self, app, allow_public: bool = False):
        self.app, self.allow_public = app, allow_public

    async def __call__(self, scope, receive, send):
        if scope["type"] in ("http", "websocket") and not self.allow_public:
            host = (scope.get("client") or (None, None))[0]
            if not is_private(host):
                log.warning("refused non-private client", extra={"ctx": {"client": host, "path": scope.get("path")}})
                if scope["type"] == "websocket":
                    await send({"type": "websocket.close", "code": 4403})
                    return
                body = json.dumps({"detail": "VYOMA accepts clients from private networks only"}).encode()
                await send({"type": "http.response.start", "status": 403, "headers": [(b"content-type", b"application/json")]})
                await send({"type": "http.response.body", "body": body})
                return
        await self.app(scope, receive, send)

"""LAN IP detection, QR code launcher, and aiohttp app setup (Person 2)."""

from pathlib import Path
import socket
import qrcode
from aiohttp import web
from server.protocols.auth import register_auth_routes
from server.protocols.ws_adapter import WebSocketAdapter
from server.protocols.http_adapter import HTTPAdapter

CLIENT_DIR = Path(__file__).resolve().parents[2] / "client"


def get_local_ip() -> str:
    """Detect this machine's LAN IPv4 address for phone Wi-Fi access."""
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        sock.connect(("8.8.8.8", 80))
        return sock.getsockname()[0]
    except OSError:
        return "127.0.0.1"
    finally:
        sock.close()


def print_qr(port: int = 8080) -> str:
    """Print an ASCII QR code for http://<local-ip>:<port>."""
    url = f"http://{get_local_ip()}:{port}"
    print(f"\nOpen this QR on your phone: {url}\n")
    qr = qrcode.QRCode(border=5)
    qr.add_data(url)
    qr.make(fit=True)
    qr.print_ascii(invert=True)
    return url


def _file_handler(path: Path):
    async def _serve(_request: web.Request) -> web.FileResponse:
        return web.FileResponse(path)
    return _serve


def create_app(core, client_dir: Path | str | None = None, user_store=None) -> web.Application:
    """Create the aiohttp app with protocol adapters, optional auth, and static web client."""
    app = web.Application()
    app["core"] = core

    WebSocketAdapter().register_routes(app)
    HTTPAdapter().register_routes(app)

    if user_store is not None:
        register_auth_routes(app, user_store, core)

    async def _handle_meta(_request: web.Request) -> web.Response:
        return web.json_response(
            {"ok": True, "db_id": getattr(core, "db_id", None)},
            headers={"Cache-Control": "no-store"},
        )

    app.router.add_get("/meta", _handle_meta)

    # Serve Person 3's client files without shadowing later API routes like /stats
    static_dir = Path(client_dir) if client_dir is not None else CLIENT_DIR
    if static_dir.is_dir():
        if (static_dir / "index.html").is_file():
            serve_index = _file_handler(static_dir / "index.html")
            app.router.add_get("/", serve_index)
            app.router.add_get("/index.html", serve_index)
        if (static_dir / "style.css").is_file():
            app.router.add_get("/style.css", _file_handler(static_dir / "style.css"))
        if (static_dir / "js").is_dir():
            app.router.add_static("/js", static_dir / "js", name="client_js")

    return app


def run_server(core, host: str = "0.0.0.0", port: int = 8080, user_store=None) -> None:
    """Print the QR code and start the server on all network interfaces."""
    app = create_app(core, user_store=user_store)
    print_qr(port=port)
    web.run_app(app, host=host, port=port)

import socket
import qrcode 
from aiohttp import web
from server.protocols.ws_adapter import websocket_handler
from server.protocols.http_adapter import http_send_handler, http_poll_handler

def get_local_ip() -> str:
    
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        sock.connect(("8.8.8.8", 80))
        return sock.getsockname()[0]
    except OSError:
        return "127.0.0.1"
    finally:
        sock.close()

def print_qr(port : int = 8080) -> str:
    ip = get_local_ip()
    url = f"http://{ip}:{port}"
    print(f"\nOpen this qr on your phone: {url}\n ")
    qr = qrcode.QRCode(border=5)
    qr.add_data(url)
    qr.make(fit=True)
    qr.print_ascii(invert=True)
    return url

def create_app(core) -> web.Application:
    """Builds the aiohttp web application and registers Person 2's routes."""
    app = web.Application()
    app["core"] = core

    app.router.add_get("/ws", websocket_handler)
    app.router.add_post("/send", http_send_handler)
    app.router.add_get("/poll", http_poll_handler)
    return app


def run_server(core, host: str = "0.0.0.0", port: int = 8080) -> None:
    """Starts the server on all network interfaces and displays the QR code."""
    app = create_app(core)
    print_qr(port=port)
    web.run_app(app, host=host, port=port)
"""Main server entrypoint wiring Storage, Core, Protocols, Auth, Stats, and QR launch."""

import argparse
import os
from aiohttp import web
from server.core.core import MessagingCore
from server.metrics.stats_handler import register_stats_routes
from server.net.network import create_app, print_qr
from server.storage.sqlite_store import SqliteMessageStore
from server.storage.user_store import UserStore


def build_app(db_path: str = "chat.db", enable_auth: bool = True) -> web.Application:
    """Wire SqliteMessageStore -> MessagingCore -> create_app -> register_stats_routes."""
    store = SqliteMessageStore(db_path)
    core = MessagingCore(store=store)
    user_store = UserStore(db_path) if enable_auth else None

    app = create_app(core, user_store=user_store)
    register_stats_routes(app, core)

    async def _cleanup(_app: web.Application) -> None:
        core.close()
        store.close()
        if user_store is not None:
            user_store.close()

    app.on_cleanup.append(_cleanup)
    return app


def main() -> None:
    """Parse CLI arguments, print the Wi-Fi QR code, and run the messaging server."""
    parser = argparse.ArgumentParser(description="Run the CSEN 503 Real-Time Messaging Server.")
    parser.add_argument("--host", default="0.0.0.0", help="Bind host (default: 0.0.0.0)")
    parser.add_argument("--port", type=int, default=8080, help="Bind port (default: 8080)")
    parser.add_argument("--db", default="chat.db", help="SQLite database path (default: chat.db)")
    parser.add_argument("--no-auth", action="store_true", help="Disable account login/token checks")
    parser.add_argument("--reset", action="store_true", help="Delete existing DB files for a fresh start (auto-clears client caches)")
    args = parser.parse_args()

    if args.reset and args.db != ":memory:" and not args.db.startswith("file:"):
        for suffix in ("", "-wal", "-shm"):
            target = args.db + suffix
            if os.path.exists(target):
                os.remove(target)
        print(f"Reset database '{args.db}' — clients will automatically clear local cache.")

    app = build_app(db_path=args.db, enable_auth=not args.no_auth)
    print_qr(port=args.port)
    web.run_app(app, host=args.host, port=args.port)


if __name__ == "__main__":
    main()

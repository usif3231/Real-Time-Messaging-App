"""Account registration, login, and token verification (Extra Feature 1)."""

import json
import secrets
from typing import Any
from aiohttp import web
from server.protocols.validation import make_error


class AuthManager:
    """Issues session tokens backed by Person 4's UserStore and verifies them."""

    def __init__(self, user_store: Any, core: Any = None) -> None:
        self.user_store = user_store
        self.core = core
        self._tokens: dict[str, str] = {}  # token -> username

    def issue_token(self, username: str) -> str:
        """Create and store a random bearer token for an authenticated user."""
        token = secrets.token_urlsafe(32)
        self._tokens[token] = username
        return token

    def verify(self, user: str, token: str | None) -> bool:
        """Accept either a valid session token issued by /login|/register or a valid password."""
        if not isinstance(user, str) or not user.strip() or not isinstance(token, str) or not token:
            return False
        if self._tokens.get(token) == user:
            return True
        return bool(self.user_store.authenticate(user, token))

    def verify_token(self, token: str | None) -> str | None:
        """Return the authenticated username for an active session token, or None."""
        if not isinstance(token, str) or not token:
            return None
        return self._tokens.get(token)

    def user_exists(self, username: str) -> bool:
        """Return True if username is registered (or if store lacks existence lookup)."""
        if not isinstance(username, str) or not username.strip():
            return False
        exists_fn = getattr(self.user_store, "username_exists", None)
        if not callable(exists_fn):
            return True
        return bool(exists_fn(username.strip()))

    def list_users(self) -> list[str]:
        """Return all registered usernames sorted alphabetically."""
        list_fn = getattr(self.user_store, "list_users", None)
        if callable(list_fn):
            return list(list_fn())
        return sorted(set(self._tokens.values()))

    def register_routes(self, app: web.Application) -> None:
        """Mount /register, /login, /users, and /users/exists on the aiohttp application."""
        app.router.add_post("/register", self.handle_register)
        app.router.add_post("/login", self.handle_login)
        app.router.add_get("/users", self.handle_list_users)
        app.router.add_get("/users/exists", self.handle_user_exists)

    @staticmethod
    async def _parse_credentials(request: web.Request) -> tuple[str | None, str | None, str | None]:
        try:
            data = json.loads(await request.text())
        except json.JSONDecodeError:
            return None, None, "Invalid JSON format"
        if not isinstance(data, dict):
            return None, None, "Body must be a JSON object"

        raw_user = data.get("username") if data.get("username") is not None else data.get("user")
        password = data.get("password")
        username = raw_user.strip() if isinstance(raw_user, str) else ""
        if not username or not isinstance(password, str) or not password:
            return None, None, "Both 'username' and 'password' are required"
        return username, password, None

    async def handle_register(self, request: web.Request) -> web.Response:
        """Register a new account via POST /register and return a session token."""
        username, password, err = await self._parse_credentials(request)
        if err or username is None or password is None:
            return web.json_response(make_error(err or "Invalid request"), status=400)

        if not self.user_store.register(username, password):
            return web.json_response(make_error("Username already exists"), status=409)

        token = self.issue_token(username)
        return web.json_response(
            {"ok": True, "user": username, "token": token, "db_id": getattr(self.core, "db_id", None)},
            status=201,
        )

    async def handle_login(self, request: web.Request) -> web.Response:
        """Verify credentials via POST /login and return a session token."""
        username, password, err = await self._parse_credentials(request)
        if err or username is None or password is None:
            return web.json_response(make_error(err or "Invalid request"), status=400)

        if not self.user_store.authenticate(username, password):
            return web.json_response(make_error("Invalid username or password"), status=401)

        token = self.issue_token(username)
        return web.json_response(
            {"ok": True, "user": username, "token": token, "db_id": getattr(self.core, "db_id", None)}
        )

    async def handle_user_exists(self, request: web.Request) -> web.Response:
        """Check whether a recipient username is registered via GET /users/exists?username=<name>."""
        auth_header = request.headers.get("Authorization", "")
        token = auth_header[7:].strip() if auth_header.startswith("Bearer ") else request.query.get("token", "").strip()
        if not self.verify_token(token):
            return web.json_response(make_error("Authentication failed"), status=401)

        raw_name = request.query.get("username") or request.query.get("user") or ""
        username = raw_name.strip()
        if not username:
            return web.json_response(make_error("Query parameter 'username' is required"), status=400)

        return web.json_response({"ok": True, "username": username, "exists": self.user_exists(username)})

    async def handle_list_users(self, request: web.Request) -> web.Response:
        """List all registered users with live online status via GET /users."""
        auth_header = request.headers.get("Authorization", "")
        token = auth_header[7:].strip() if auth_header.startswith("Bearer ") else request.query.get("token", "").strip()
        if not self.verify_token(token):
            return web.json_response(make_error("Authentication failed"), status=401)

        online_fn = getattr(self.core, "online_users", None)
        online_set = set(online_fn()) if callable(online_fn) else set()
        registered = set(self.list_users()) | online_set
        users = [
            {"username": u, "online": u in online_set}
            for u in sorted(registered, key=lambda name: (name not in online_set, name.lower()))
        ]
        return web.json_response(
            {"ok": True, "users": users, "db_id": getattr(self.core, "db_id", None)},
            headers={"Cache-Control": "no-store"},
        )


def register_auth_routes(app: web.Application, user_store: Any, core: Any = None) -> AuthManager:
    """Attach /register, /login, /users, and core.authenticate verification to the app."""
    auth = AuthManager(user_store, core=core)
    auth.register_routes(app)
    app["auth"] = auth
    if core is not None:
        core.authenticate = auth.verify
    return auth

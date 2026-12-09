"""Account registration, login, and token verification (Extra Feature 1)."""

import json
import secrets
from typing import Any
from aiohttp import web
from server.protocols.validation import make_error


class AuthManager:
    """Issues session tokens backed by Person 4's UserStore and verifies them."""

    def __init__(self, user_store: Any) -> None:
        self.user_store = user_store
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

    def register_routes(self, app: web.Application) -> None:
        """Mount POST /register and POST /login on the aiohttp application."""
        app.router.add_post("/register", self.handle_register)
        app.router.add_post("/login", self.handle_login)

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
        return web.json_response({"ok": True, "user": username, "token": token}, status=201)

    async def handle_login(self, request: web.Request) -> web.Response:
        """Verify credentials via POST /login and return a session token."""
        username, password, err = await self._parse_credentials(request)
        if err or username is None or password is None:
            return web.json_response(make_error(err or "Invalid request"), status=400)

        if not self.user_store.authenticate(username, password):
            return web.json_response(make_error("Invalid username or password"), status=401)

        token = self.issue_token(username)
        return web.json_response({"ok": True, "user": username, "token": token})


def register_auth_routes(app: web.Application, user_store: Any, core: Any = None) -> AuthManager:
    """Attach /register, /login, and core.authenticate verification to the app."""
    auth = AuthManager(user_store)
    auth.register_routes(app)
    app["auth"] = auth
    if core is not None:
        core.authenticate = auth.verify
    return auth

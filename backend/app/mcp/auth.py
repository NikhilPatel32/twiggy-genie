import logging
from contextvars import ContextVar
from uuid import UUID

from starlette.concurrency import run_in_threadpool
from starlette.datastructures import Headers
from starlette.responses import JSONResponse
from starlette.types import Scope, Receive, Send

from app.db.database import SessionLocal
from app.errors import CommerceError
from app.services.auth import authenticate

logger = logging.getLogger(__name__)


_current_user: ContextVar[UUID | None] = ContextVar("mcp_user", default=None)


def authenticated_user_id() -> UUID:
    user_id = _current_user.get()

    if user_id is None:
        raise CommerceError("UNAUTHORIZED", "MCP authentication required.", 401)

    return user_id


def verify_token(token: str) -> UUID:
    with SessionLocal() as db:
        return authenticate(db, token)


class MCPGateway:
    """Authenticate requests before handing them to the MCP SDK."""

    async def __call__(self, scope: Scope, receive: Receive, send: Send):
        headers = Headers(scope=scope).getlist("authorization")

        parts = headers[0].split() if len(headers) == 1 else []

        try:
            if len(parts) != 2 or parts[0].lower() != "bearer":
                raise CommerceError("UNAUTHORIZED", "Bearer token required.", 401)

            user_id = await run_in_threadpool(verify_token, parts[1])

        except CommerceError:
            response = JSONResponse(
                {
                    "error": {
                        "code": "UNAUTHORIZED",
                        "message": ("Missing, invalid or expired bearer token."),
                    }
                },
                status_code=401,
                headers={"WWW-Authenticate": "Bearer"},
            )

            await response(scope, receive, send)
            return

        except Exception as exc:
            logger.error("MCP authentication unavailable: %s", type(exc).__name__)

            response = JSONResponse(
                {
                    "error": {
                        "code": "AUTH_UNAVAILABLE",
                        "message": "Authentication unavailable.",
                    }
                },
                status_code=503,
            )

            await response(scope, receive, send)
            return

        context_token = _current_user.set(user_id)

        try:
            await scope["app"].state.mcp_http(scope, receive, send)

        finally:
            _current_user.reset(context_token)

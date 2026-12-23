import os
import time

from contextlib import asynccontextmanager

import httpx

from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

from app.agent.schemas import ToolFailure


class CommerceClient:

    def __init__(self, session, profile, emit):
        self.session = session
        self.profile = profile
        self.emit = emit
        self.trace = []

    async def call(self, name, **args):

        args = {k: v for k, v in args.items() if v is not None}

        start = time.monotonic()

        await self.emit("tool_call", {"name": name})

        ok = False

        try:

            result = await self.session.call_tool(name, args)

            if result.isError:

                safe = {
                    "DIET_VIOLATION",
                    "ALLERGEN_VIOLATION",
                    "BUDGET_EXCEEDED",
                    "RESTAURANT_CLOSED",
                    "CITY_MISMATCH",
                    "MIXED_RESTAURANTS",
                    "STALE_CONFIRMATION",
                    "CONFIRMATION_EXPIRED",
                    "CONFIRMATION_USED",
                    "INVALID_CONFIRMATION",
                    "HIGH_VALUE_APPROVAL_REQUIRED",
                    "EMPTY_CART",
                    "PRICE_CHANGED",
                    "ORDER_NOT_FOUND",
                    "CANCELLATION_NOT_ALLOWED",
                    "ITEM_NOT_FOUND",
                    "QUANTITY_LIMIT",
                }

                code = next(
                    (c for c in sorted(safe) if c in str(result.content)),
                    "TOOL_ERROR",
                )

                raise ToolFailure(code)

            if result.structuredContent is None:
                raise ToolFailure("INVALID_TOOL_RESULT")

            ok = True

            return result.structuredContent

        except ToolFailure:
            raise

        except Exception:

            # A remote mutation might already have succeeded.
            # Do not automatically retry it.
            raise ToolFailure("TRANSPORT_UNCERTAIN") from None

        finally:

            event = {
                "name": name,
                "ok": ok,
                "latency_ms": round((time.monotonic() - start) * 1000),
            }

            self.trace.append(event)

            await self.emit("tool_result", event)


@asynccontextmanager
async def open_commerce(token, emit, transport=None):

    base = os.getenv(
        "TWIGGY_BASE_URL",
        "http://127.0.0.1:8000",
    ).rstrip("/")

    async with httpx.AsyncClient(
        headers={"Authorization": f"Bearer {token}"},
        timeout=30,
        trust_env=False,
        transport=transport,
    ) as http:

        # Profile retrieval uses the existing authenticated API.
        response = await http.get(base + "/api/profile")

        response.raise_for_status()

        async with streamable_http_client(
            base + "/mcp",
            http_client=http,
        ) as (read, write, _):

            async with ClientSession(read, write) as session:

                await session.initialize()

                yield CommerceClient(
                    session,
                    response.json(),
                    emit,
                )

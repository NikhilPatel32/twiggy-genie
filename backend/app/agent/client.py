import os
import time
import asyncio

from contextlib import asynccontextmanager, suppress

import httpx

from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

from app.agent.schemas import ToolFailure


class CommerceClient:

    def __init__(self, session, profile, emit, *, cart_context=None):
        self.session = session
        self.profile = profile
        self.emit = emit
        self.trace = []
        self.cart_context = cart_context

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


class LazyMCP:
    """Keep MCP's AnyIO session lifetime within a single owning task.

    LangGraph nodes may run in different tasks. The worker lazily opens the
    SDK transport, serializes calls, and closes it from the same task.
    """
    def __init__(self, base, http):
        self.base = base
        self.http = http
        self.queue = asyncio.Queue()
        self.worker = None
        self.failed = False

    async def _run(self):
        current = None
        try:
            async with streamable_http_client(
                self.base + "/mcp", http_client=self.http
            ) as (read, write, _):
                async with ClientSession(read, write) as session:
                    await session.initialize()
                    while True:
                        current = await self.queue.get()
                        if current is None:
                            break
                        name, args, future = current
                        # Never retry a mutation automatically.
                        result = await session.call_tool(name, args)
                        if not future.done():
                            future.set_result(result)
                        current = None
        except Exception:
            self.failed = True
            if current is not None and not current[2].done():
                current[2].set_exception(ToolFailure("TRANSPORT_UNCERTAIN"))
            while not self.queue.empty():
                item = self.queue.get_nowait()
                if item is not None and not item[2].done():
                    item[2].set_exception(ToolFailure("TRANSPORT_UNCERTAIN"))

    async def call_tool(self, name, args):
        if self.failed:
            raise ToolFailure("TRANSPORT_UNCERTAIN")
        future = asyncio.get_running_loop().create_future()
        self.queue.put_nowait((name, args, future))
        if self.worker is None:
            self.worker = asyncio.create_task(self._run())
        return await future

    async def close(self, *, abort=False):
        if self.worker is None:
            return
        if abort:
            self.worker.cancel()
        else:
            self.queue.put_nowait(None)
        with suppress(asyncio.CancelledError):
            await self.worker


@asynccontextmanager
async def open_commerce(token, emit, transport=None):
    base = os.getenv(
        "TWIGGY_BASE_URL", "http://127.0.0.1:8000"
    ).rstrip("/")

    async with httpx.AsyncClient(
        headers={"Authorization": f"Bearer {token}"},
        timeout=30,
        trust_env=False,
        transport=transport,
    ) as http:
        # Read fresh authenticated context, but initialize MCP only if the
        # selected intent actually needs a tool.
        profile_response = await http.get(base + "/api/profile")
        profile_response.raise_for_status()
        cart_response = await http.get(base + "/api/cart")
        cart_response.raise_for_status()

        session = LazyMCP(base, http)
        try:
            yield CommerceClient(
                session, profile_response.json(), emit,
                cart_context=cart_response.json(),
            )
        except BaseException:
            await session.close(abort=True)
            raise
        else:
            await session.close()

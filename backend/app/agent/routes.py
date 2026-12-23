import asyncio
import json
import logging

from contextlib import suppress

from fastapi import APIRouter, Depends

from fastapi.security import (
    HTTPBearer,
    HTTPAuthorizationCredentials,
)

from fastapi.responses import StreamingResponse
from starlette.concurrency import run_in_threadpool
from app.mcp.auth import verify_token
from app.errors import CommerceError
from app.agent.schemas import ChatInput
from app.agent.store import run_turn, read_state

router = APIRouter(
    prefix="/api/genie",
    tags=["Genie"],
)

bearer = HTTPBearer(auto_error=False)

logger = logging.getLogger(__name__)


async def identity(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer),
):

    if not credentials or credentials.scheme.lower() != "bearer":

        raise CommerceError(
            "UNAUTHORIZED",
            "Bearer token required.",
            401,
        )

    uid = await run_in_threadpool(
        verify_token,
        credentials.credentials,
    )

    return uid, credentials.credentials


async def noop(event, data):
    pass


async def execute(body, auth, emit):

    try:

        return await run_turn(
            *auth,
            body,
            emit,
        )

    except CommerceError:
        raise

    except Exception as exc:

        logger.error(
            "Genie turn failed: %s",
            type(exc).__name__,
        )

        raise CommerceError(
            "TURN_FAILED",
            "Turn interrupted. Review your cart and orders.",
            503,
        ) from None


@router.get("/state")
async def state(auth=Depends(identity)):

    return await read_state(auth[0])


@router.post("/chat")
async def chat(
    body: ChatInput,
    auth=Depends(identity),
):

    return await execute(body, auth, noop)


@router.post("/chat/stream")
async def stream(
    body: ChatInput,
    auth=Depends(identity),
):

    async def events():

        queue = asyncio.Queue()

        async def emit(event, data):

            await queue.put((event, data))

        async def worker():

            try:

                await emit(
                    "final",
                    await execute(body, auth, emit),
                )

            except CommerceError as exc:

                await emit(
                    "error",
                    {
                        "code": exc.code,
                        "message": exc.message,
                    },
                )

            finally:
                await queue.put(None)

        task = asyncio.create_task(worker())

        try:

            while True:

                try:

                    item = await asyncio.wait_for(
                        queue.get(),
                        timeout=15,
                    )

                except TimeoutError:

                    yield ": heartbeat\n\n"

                    continue

                if item is None:
                    break

                event, data = item

                yield (
                    f"event: {event}\n"
                    f"data: {json.dumps(data, ensure_ascii=False)}"
                    "\n\n"
                )

        finally:

            if not task.done():
                task.cancel()

            with suppress(asyncio.CancelledError):
                await task

    return StreamingResponse(
        events(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )

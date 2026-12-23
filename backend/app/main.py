import asyncio
import logging

from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from starlette.concurrency import run_in_threadpool
from starlette.routing import Route

from app.config import settings

from app.db.database import engine, check_database_connection

from app.api.routes import router
from app.errors import CommerceError
from app.services.simulator import run_simulator

from app.mcp.server import create_mcp_server
from app.mcp.auth import MCPGateway
from app.agent.routes import router as genie_router

logging.basicConfig(
    level=logging.INFO,
    format=("%(asctime)s | %(levelname)s | " "%(name)s | %(message)s"),
)

logging.getLogger("httpx").setLevel(logging.WARNING)

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):

    stop = asyncio.Event()
    task = None

    try:
        database_connected = await run_in_threadpool(check_database_connection)

        if not database_connected:
            raise RuntimeError("Database health check failed")

        logger.info("PostgreSQL connection successful.")

        # Start order simulator.
        if settings.SIMULATOR_ENABLED:
            task = asyncio.create_task(run_simulator(stop))

        # Create a fresh MCP server for this application lifespan.
        mcp = create_mcp_server()

        app.state.mcp_http = mcp.streamable_http_app()

        # Start MCP's Streamable HTTP session manager.
        async with mcp.session_manager.run():
            yield

    finally:
        stop.set()

        if task:
            await task

        await run_in_threadpool(engine.dispose)


app = FastAPI(
    title=settings.APP_NAME,
    version="0.4.0",
    debug=settings.DEBUG,
    lifespan=lifespan,
)


app.add_middleware(
    CORSMiddleware,
    allow_origins=[settings.FRONTEND_ORIGIN],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


app.include_router(router)
app.include_router(genie_router)


@app.exception_handler(CommerceError)
def handle_commerce_error(request: Request, exc: CommerceError):
    headers = {"WWW-Authenticate": "Bearer"} if exc.status == 401 else {}

    return JSONResponse(
        status_code=exc.status,
        content={"error": {"code": exc.code, "message": exc.message}},
        headers=headers,
    )


@app.get("/")
def root():
    return {"message": "Welcome to Twiggy Genie", "version": "0.4.0", "docs": "/docs"}


@app.get("/api/health")
def health_check():
    return {
        "status": "healthy",
        "service": settings.APP_NAME,
        "environment": settings.APP_ENV,
    }


@app.get("/api/health/db")
def database_health_check():
    try:
        if not check_database_connection():
            raise RuntimeError("Database health check failed.")

        return {"status": "healthy", "database": "connected"}

    except Exception:
        logger.exception("Database health check failed")

        return JSONResponse(
            status_code=503, content={"status": "unhealthy", "database": "disconnected"}
        )


# Register the exact MCP path.
# MCPGateway authenticates every MCP request.
app.router.routes.append(Route("/mcp", endpoint=MCPGateway()))

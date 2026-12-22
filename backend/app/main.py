import asyncio
import logging
from contextlib import asynccontextmanager
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool
from app.config import settings
from app.db.database import engine, check_database_connection
from app.api.routes import router
from app.errors import CommerceError
from app.services.simulator import run_simulator

logging.basicConfig(
    level=logging.INFO, format="%(asctime)s | %(levelname)s | %(name)s | %(message)s"
)
# HTTPX can log Geocoding URLs containing sensitive query parameters.
logging.getLogger("httpx").setLevel(logging.WARNING)
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    stop = asyncio.Event()
    task = None
    try:
        if not await run_in_threadpool(check_database_connection):
            raise RuntimeError("Database health check failed")
        logger.info("PostgreSQL connection successful.")
        if settings.SIMULATOR_ENABLED:
            task = asyncio.create_task(run_simulator(stop))
        yield
    finally:
        stop.set()
        if task:
            await task
        await run_in_threadpool(engine.dispose)


app = FastAPI(
    title=settings.APP_NAME, version="0.2.0", debug=settings.DEBUG, lifespan=lifespan
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[settings.FRONTEND_ORIGIN],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.include_router(router)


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
    return {"message": "Welcome to Twiggy Genie", "version": "0.2.0", "docs": "/docs"}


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

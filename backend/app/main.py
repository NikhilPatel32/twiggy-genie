import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool

from app.config import settings
from app.db.database import (
    engine,
    check_database_connection,
)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
)

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("Starting %s", settings.APP_NAME)

    try:
        database_connected = await run_in_threadpool(check_database_connection)

        if not database_connected:
            raise RuntimeError("Database health check failed.")

        logger.info("PostgreSQL connection successful.")

        yield

    finally:
        await run_in_threadpool(engine.dispose)
        logger.info("Application shutdown complete.")


app = FastAPI(
    title=settings.APP_NAME,
    description="AI-powered food ordering and commerce platform",
    version="0.1.0",
    debug=settings.DEBUG,
    lifespan=lifespan,
)


# Allow requests from the React frontend
app.add_middleware(
    CORSMiddleware,
    allow_origins=[settings.FRONTEND_ORIGIN],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/")
def root():
    return {
        "message": "Welcome to Twiggy Genie",
        "version": "0.1.0",
        "docs": "/docs",
    }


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

        return {
            "status": "healthy",
            "database": "connected",
        }

    except Exception:
        logger.exception("Database health check failed.")

        return JSONResponse(
            status_code=503,
            content={
                "status": "unhealthy",
                "database": "disconnected",
            },
        )

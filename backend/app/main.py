import logging
import sys
from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from app.config import settings

logging.basicConfig(level=settings.LOG_LEVEL)
logger = logging.getLogger(__name__)

if sys.platform == "win32":
    logger.warning("Windows detected: 'easysnmp' and 'nmap' require manual installation. "
                   "It's highly recommended to run the backend via Docker for full functionality.")


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Startup/shutdown lifecycle — APScheduler lives here."""
    # Ensure all ORM tables exist (safe: checkfirst=True by default)
    from app.models import Base
    from app.database import engine
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    from app.runtime_schema import ensure_runtime_schema
    await ensure_runtime_schema(engine)
    logger.info("Database tables verified/created")

    from app.workers.scheduler import init_scheduler, shutdown_scheduler
    init_scheduler()
    logger.info("FastAPI startup complete — scheduler running")
    yield
    shutdown_scheduler()
    logger.info("FastAPI shutdown complete")


app = FastAPI(
    title=settings.PROJECT_NAME,
    openapi_url=f"{settings.API_V1_STR}/openapi.json",
    docs_url="/docs",
    redoc_url="/redoc",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

from app.api.v1.router import api_router

app.include_router(api_router, prefix=settings.API_V1_STR)

@app.get("/health")
async def health_check():
    return {
        "status": "ok",
        "environment": settings.ENVIRONMENT,
        "project": settings.PROJECT_NAME
    }

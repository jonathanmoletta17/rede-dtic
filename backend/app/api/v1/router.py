from fastapi import APIRouter
from app.api.v1 import (
    alerts,
    assets,
    collection_credentials,
    correlation,
    credentials,
    dashboard,
    identities,
    ingestion,
    metrics,
    scans,
    search,
    telemetry,
)
api_router = APIRouter()

api_router.include_router(dashboard.router, prefix="/dashboard", tags=["Dashboard"])
api_router.include_router(assets.router, prefix="/assets", tags=["Assets"])
api_router.include_router(identities.router, prefix="/identities", tags=["Identities"])
api_router.include_router(alerts.router, prefix="/alerts", tags=["Alerts"])
api_router.include_router(metrics.router, prefix="/metrics", tags=["Metrics"])
api_router.include_router(search.router, prefix="/search", tags=["Search"])
api_router.include_router(correlation.router, prefix="/correlation", tags=["Correlation"])
api_router.include_router(credentials.router, prefix="/credentials", tags=["Credentials"])
api_router.include_router(collection_credentials.router, prefix="/collection-credentials", tags=["Collection Credentials"])
api_router.include_router(ingestion.router, prefix="/ingestion", tags=["Ingestion"])
api_router.include_router(scans.router, prefix="/scans", tags=["Scans"])
api_router.include_router(telemetry.router, prefix="/telemetry", tags=["Telemetry"])

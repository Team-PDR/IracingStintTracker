import logging
import os
import sys

from fastapi import FastAPI
from mangum import Mangum

from app.routes import (
    lap_router,
    pit_router,
    session_router,
    stint_router,
    admin_router,
    event_router,
)

logging.basicConfig(
    level=logging.DEBUG,
    format="%(asctime)s [%(levelname)s] [%(name)s:%(lineno)d] %(message)s",
    handlers=[
        logging.StreamHandler(sys.stdout),
    ],
)

# Interactive docs and the OpenAPI schema list every route (admin included),
# so they are off unless explicitly enabled, e.g. for local development.
_docs_enabled = os.getenv("ENABLE_API_DOCS", "").lower() in ("1", "true", "yes")

app = FastAPI(
    docs_url="/docs" if _docs_enabled else None,
    redoc_url="/redoc" if _docs_enabled else None,
    openapi_url="/openapi.json" if _docs_enabled else None,
)

app.include_router(admin_router.router)
app.include_router(session_router.router)
app.include_router(stint_router.router)
app.include_router(pit_router.router)
app.include_router(lap_router.router)
app.include_router(event_router.router)


@app.get("/")
def root():
    return {"message": "PDR Sim Racing Solutions Stint Track Server"}


@app.get("/health")
def get_health():
    return {"status: ok"}


handler = Mangum(app, lifespan="off")

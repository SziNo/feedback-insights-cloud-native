"""Health, readiness and metrics endpoints.

They live at the root, not under /api: CloudFront forwards only /api/* to the
backend, so these stay inside the cluster (probes and Prometheus reach the pod
directly) and /metrics is never public.
"""

import logging

from fastapi import APIRouter, Request, Response
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest
from sqlalchemy.exc import SQLAlchemyError

from feedback_insights.db import ping

router = APIRouter(include_in_schema=False)
logger = logging.getLogger("health")


@router.get("/healthz")
async def healthz() -> dict[str, str]:
    # Alive means the process answers. It deliberately does not check the
    # database: a database outage must not make Kubernetes restart every pod.
    return {"status": "ok"}


@router.get("/readyz")
def readyz(request: Request, response: Response) -> dict[str, str]:
    # A plain `def`: FastAPI runs it in a thread, so the blocking database call
    # does not stop the event loop.
    try:
        ping(request.app.state.engine)
    except SQLAlchemyError as exc:
        # The reason goes to the log, not to the response.
        logger.warning("database not ready", extra={"error": type(exc).__name__})
        response.status_code = 503
        return {"status": "unavailable"}
    return {"status": "ok"}


@router.get("/metrics")
async def metrics() -> Response:
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)

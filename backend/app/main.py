"""wattwin_v_oip backend application factory."""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app import __version__
from app.api.routes import agent_gateway, health, v1
from app.core.auth import parse_users
from app.core.config import get_settings
from app.db.session import init_db, make_session_factory
from app.domain.validator import VerdictSigner
from app.services import pipeline as pl
from app.services.experiment_worker import ExperimentWorker

log = logging.getLogger("watttwin")


@asynccontextmanager
async def _lifespan(app: FastAPI) -> AsyncIterator[None]:
    init_db(app.state.session_factory)
    with app.state.session_factory() as db:
        pl.get_twin(db)
        pl.interrupt_active_experiments(db)
    try:
        yield
    finally:
        app.state.experiment_worker.shutdown()


def create_app(database_url: str | None = None) -> FastAPI:
    s = get_settings()
    app = FastAPI(
        lifespan=_lifespan,
        title="wattwin_v_oip API",
        version=__version__,
        description="Simulation-first industrial digital twin. All energy results are simulated "
        "or modelled; no real-plant savings are claimed.",
    )
    origins = [o for o in s.cors_origins.split(",") if o]
    if origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=origins,
            allow_credentials=False,
            allow_methods=["GET", "POST"],
            allow_headers=["authorization", "content-type"],
        )

    prod = s.env == "production"
    if prod and (
        s.jwt_secret.startswith("dev-only") or s.agent_service_token == "dev-agent-token" or not s.validator_key_b64
    ):
        raise RuntimeError(
            "production requires WATTTWIN_JWT_SECRET, WATTTWIN_AGENT_SERVICE_TOKEN "
            "and WATTTWIN_VALIDATOR_KEY_B64 (fail closed)"
        )
    app.state.session_factory = make_session_factory(database_url or s.database_url)
    app.state.users = parse_users(s.users)
    app.state.jwt_secret, app.state.jwt_ttl = s.jwt_secret, s.jwt_ttl_minutes
    app.state.agent_token = s.agent_service_token
    app.state.agent_url, app.state.agent_key = s.agent_service_url, s.agent_service_key
    if s.validator_key_b64:
        app.state.signer = VerdictSigner.from_b64(s.validator_key_b64)
    else:
        log.warning("no WATTTWIN_VALIDATOR_KEY_B64: using an ephemeral validator key")
        app.state.signer = VerdictSigner()
    app.state.experiment_worker = ExperimentWorker(app.state.session_factory, app.state.signer)
    app.include_router(health.router, prefix="/api/v1")
    app.include_router(v1.router, prefix="/api/v1")
    app.include_router(agent_gateway.router, prefix="/api/v1")
    return app


def _default_app() -> FastAPI:
    return create_app()


app = _default_app()

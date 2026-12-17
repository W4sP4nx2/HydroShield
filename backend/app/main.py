from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from .api import cases, evidence, reviews, system, vision
from .api.guards import Guards
from .auth import RoleAuthorizer
from .services import DisabledSynthesizer as DisabledSynthesizer
from .services import Services as Services
from .services import build_services as build_services


def create_app(services: Services | None = None) -> FastAPI:
    services = services or build_services()
    if services.authorizer is None:
        services.authorizer = RoleAuthorizer.from_sources(
            services.settings.token_registry_path,
            services.settings.api_token,
        )

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        yield
        services.evidence.close()

    app = FastAPI(
        title="HydroShield Edge API",
        version="0.2.0",
        description=(
            "Local ONNX waterline inference with basin-isolated evidence and "
            "conformal-gated Ollama synthesis."
        ),
        lifespan=lifespan,
    )
    app.state.services = services

    if services.settings.cors_allowed_origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=list(services.settings.cors_allowed_origins),
            allow_credentials=False,
            allow_methods=["GET", "POST", "OPTIONS"],
            allow_headers=["Authorization", "Content-Type"],
        )

    @app.middleware("http")
    async def security_headers(request, call_next):
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Cache-Control"] = "no-store"
        return response

    guards = Guards(services)
    system.register(app, services, guards)
    cases.register(app, services, guards)
    evidence.register(app, services, guards)
    reviews.register(app, services, guards)
    vision.register(app, services, guards)
    return app


app = create_app()

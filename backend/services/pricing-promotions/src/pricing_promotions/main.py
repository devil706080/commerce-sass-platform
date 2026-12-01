from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from jwt import PyJWKClient

from pricing_promotions.api.routes import router
from pricing_promotions.config.settings import load_settings


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    yield


def create_app() -> FastAPI:
    settings = load_settings()
    app = FastAPI(title="Pricing & Promotions Service", version="0.1.0", lifespan=lifespan)
    app.state.settings = settings
    app.state.jwks_client = (
        PyJWKClient(settings.oidc_jwks_url, timeout=3) if settings.oidc_jwks_url else None
    )

    @app.get("/health", tags=["health"])
    def health() -> dict[str, str]:
        return {"status": "ok", "service": "pricing-promotions"}

    app.include_router(router)
    return app


app = create_app()

from contextlib import asynccontextmanager

import httpx
from fastapi import FastAPI

from cart.config.settings import load_settings
from cart.api.routes import router


@asynccontextmanager
async def lifespan(application: FastAPI):
    with httpx.Client(timeout=2.0, limits=httpx.Limits(max_connections=32, max_keepalive_connections=16)) as client:
        application.state.commerce_client = client
        yield


app = FastAPI(title="Cart Service", version="0.1.0", lifespan=lifespan)
app.state.settings = load_settings()


@app.get("/health", tags=["health"])
def health(): return {"status": "ok", "service": "cart"}


app.include_router(router)

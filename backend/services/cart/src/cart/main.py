from contextlib import asynccontextmanager

from fastapi import FastAPI

from cart.config import load_settings
from cart.routes import router
from cart.service import UnconfiguredCommerceGateway


@asynccontextmanager
async def lifespan(_: FastAPI):
    yield


app = FastAPI(title="Cart Service", version="0.1.0", lifespan=lifespan)
app.state.settings = load_settings()
app.state.commerce_gateway = UnconfiguredCommerceGateway()


@app.get("/health", tags=["health"])
def health(): return {"status": "ok", "service": "cart"}


app.include_router(router)

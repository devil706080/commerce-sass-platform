from contextlib import asynccontextmanager

from fastapi import FastAPI

from search_discovery.api.routes import router
from search_discovery.repositories.database import readers


@asynccontextmanager
async def lifespan(app: FastAPI):
    yield
    readers.close()


app = FastAPI(title="Search & Discovery", lifespan=lifespan)
app.include_router(router)

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from catalogue.api.routes import categories, extended, health, products, public_catalogue, search_feed
from catalogue.config.settings import load_settings

app = FastAPI(title="Catalogue Service", version="0.1.0")
app.state.settings = load_settings()
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3001"],
    allow_credentials=False,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
    allow_headers=["Authorization", "Content-Type"],
)
app.include_router(health.router)
app.include_router(products.router)
app.include_router(categories.router)
app.include_router(extended.router)
app.include_router(public_catalogue.router)
app.include_router(search_feed.router)

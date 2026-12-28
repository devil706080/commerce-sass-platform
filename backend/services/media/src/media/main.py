from fastapi import FastAPI

from media.api.documents import reviews, router as document_router
from media.api.routes import router
from media.config.settings import load_settings

app = FastAPI(title="Media Service", version="0.1.0")
app.state.settings = load_settings()
app.include_router(router)
if app.state.settings.sample_tenant:
    if app.state.settings.private_documents:
        raise RuntimeError("Sample mode cannot run with private uploads enabled")
    from media.api.samples import sample_router

    app.include_router(sample_router())
elif app.state.settings.private_documents:
    app.include_router(document_router)
    app.include_router(reviews)

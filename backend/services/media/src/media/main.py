from fastapi import FastAPI

from media.api.routes import router
from media.config.settings import load_settings

app = FastAPI(title="Media Service", version="0.1.0")
app.state.settings = load_settings()
app.include_router(router)

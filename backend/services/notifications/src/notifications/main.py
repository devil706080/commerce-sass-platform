from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from notifications.api.inbox import router as inbox_router
from notifications.api.routes import router

app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
app.include_router(router)
app.include_router(inbox_router)


@app.exception_handler(RequestValidationError)
async def invalid_event(request, error):
    return JSONResponse({"detail": "Invalid notification event"}, status_code=422)

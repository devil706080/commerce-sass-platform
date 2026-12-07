from fastapi import FastAPI

from checkout_orchestrator.api.routes import router

app = FastAPI(title="Checkout", swagger_ui_parameters={"persistAuthorization": False})
app.include_router(router)

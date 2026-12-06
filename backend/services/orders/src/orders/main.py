import psycopg
from fastapi import FastAPI

from orders.api.middleware import database_error, limit_body
from orders.api.routes import router

app = FastAPI(title="Orders", swagger_ui_parameters={"persistAuthorization": False})
app.middleware("http")(limit_body)
app.add_exception_handler(psycopg.Error, database_error)
app.include_router(router)

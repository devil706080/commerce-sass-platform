from fastapi import Request
from fastapi.responses import JSONResponse


async def limit_body(request: Request, call_next):
    if request.method == "POST":
        content_length = request.headers.get("content-length")
        if not content_length or not content_length.isascii() or not content_length.isdecimal():
            return JSONResponse({"detail": "Valid content length required"}, status_code=411)
        if len(content_length) > 6 or int(content_length) > 262144:
            return JSONResponse({"detail": "Order snapshot too large"}, status_code=413)
    return await call_next(request)


async def database_error(_request, _error):
    return JSONResponse({"detail": "Orders temporarily unavailable"}, status_code=503)

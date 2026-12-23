from typing import Any

from fastapi import Request
from fastapi.responses import JSONResponse

from app.core.i18n import translate_message


class AppError(Exception):
    def __init__(
        self,
        code: str,
        message: str,
        status_code: int = 400,
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code
        self.details = details or {}


def ok_response(data: Any = None, message: str = "success", request_id: str = "") -> dict[str, Any]:
    return {
        "code": "OK",
        "message": translate_message("OK", message),
        "data": data,
        "request_id": request_id,
    }


async def app_error_handler(request: Request, exc: AppError) -> JSONResponse:
    request_id = getattr(request.state, "request_id", "")
    return JSONResponse(
        status_code=exc.status_code,
        content={
            "code": exc.code,
            "message": translate_message(exc.code, exc.message),
            "details": exc.details,
            "request_id": request_id,
        },
    )

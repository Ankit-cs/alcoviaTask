from typing import Any


VALID_ERROR_CODES = frozenset({
    "forbidden",
    "not_found",
    "invalid_request",
    "needs_clarification",
})


class ToolError(Exception):
    """Domain error mapped directly to the tool HTTP error contract."""

    def __init__(self, code: str, message: str) -> None:
        if code not in VALID_ERROR_CODES:
            raise ValueError(f"Unsupported error code: {code}")
        self.code = code
        self.message = message
        super().__init__(message)


def ok_response(data: Any) -> dict[str, Any]:
    return {"ok": True, "data": data}


def error_response(code: str, message: str) -> dict[str, Any]:
    return {"ok": False, "error": {"code": code, "message": message}}

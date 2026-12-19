import asyncio
import os
from contextlib import asynccontextmanager
from typing import Any

import httpx
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from app.errors import ToolError, error_response, ok_response
from app.schemas import TOOL_DEFINITIONS
from app.store import DataStore
from app.tools import TOOL_HANDLERS


async def _keep_alive_loop(base_url: str) -> None:
    """Periodically ping the public Render URL so the free-tier instance stays warm."""
    target = f"{base_url.rstrip('/')}/tools"
    async with httpx.AsyncClient(timeout=15.0) as client:
        while True:
            await asyncio.sleep(600)
            try:
                await client.get(target)
            except httpx.HTTPError:
                pass


@asynccontextmanager
async def lifespan(_app: FastAPI):
    render_url = os.getenv("RENDER_EXTERNAL_URL", "").strip()
    task = asyncio.create_task(_keep_alive_loop(render_url)) if render_url else None
    try:
        yield
    finally:
        if task is not None:
            task.cancel()


app = FastAPI(title="Alcovia Assistant Tool Layer", version="1.0.0", lifespan=lifespan)
store = DataStore()


@app.exception_handler(RequestValidationError)
def validation_exception_handler(_request: Request, exc: RequestValidationError) -> JSONResponse:
    return JSONResponse(
        status_code=200,
        content=error_response("invalid_request", f"Malformed request payload: {exc.errors()[0].get('msg', 'invalid input')}"),
    )


class ToolCallRequest(BaseModel):
    caller_id: str
    role: str
    args: dict[str, Any] = Field(default_factory=dict)


@app.get("/tools")
def get_tools() -> dict[str, Any]:
    return {"tools": TOOL_DEFINITIONS}


@app.post("/reset")
def reset_state() -> dict[str, Any]:
    store.reset()
    return ok_response({"reset": True})


@app.post("/tools/{tool_name}")
def call_tool(tool_name: str, payload: ToolCallRequest) -> dict[str, Any]:
    handler = TOOL_HANDLERS.get(tool_name)
    if handler is None:
        return error_response("not_found", f"Unknown tool '{tool_name}'.")

    try:
        data = handler(store, payload.caller_id, payload.role, payload.args)
        return ok_response(data)
    except ToolError as exc:
        return error_response(exc.code, exc.message)

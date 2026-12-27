"""OpenAI-compatible API, so that other programs can use the local models. Off by default."""

import hmac
import json

import httpx
from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse, StreamingResponse

from ..errors import AppError
from ..llm import LOCAL_TIMEOUT

router = APIRouter()


def _check_key(request: Request) -> None:
    settings = request.app.state.services.settings
    if not settings.get("api_enabled"):
        raise AppError("api_disabled", 403)
    given = request.headers.get("authorization", "").removeprefix("Bearer ").strip()
    if not hmac.compare_digest(given.encode(), settings.get("api_key").encode()):
        raise AppError("api_key_wrong", 401)


def _local_model(request: Request, wanted: str) -> dict:
    services = request.app.state.services
    ready = [model for model in services.library.all() if not model["missing"]]
    for choice in (wanted, services.settings.get("default_model")):
        for model in ready:
            if choice in (model["id"], model["name"]):
                return model
    if not ready:
        raise AppError("no_model", 404)
    return ready[0]


@router.get("/v1/models")
def models(request: Request):
    _check_key(request)
    return {"object": "list", "data": [
        {"id": model["name"], "object": "model", "created": int(model["created"]), "owned_by": "local"}
        for model in request.app.state.services.library.all()]}


@router.post("/v1/chat/completions")
async def chat_completions(request: Request):
    """Pass the request to the engine unchanged, loading the model first."""
    _check_key(request)
    body = await request.json()
    if not isinstance(body, dict) or not isinstance(body.get("messages"), list):
        raise AppError("bad_request")
    runtime = request.app.state.services.runtime
    model = _local_model(request, str(body.get("model", "")))
    await runtime.gpu.acquire()
    client = httpx.AsyncClient(timeout=LOCAL_TIMEOUT, trust_env=False)
    try:
        endpoint = await runtime.load(model)
        reply = await client.send(client.build_request(
            "POST", f"{endpoint['base_url']}/chat/completions", content=json.dumps({**body, "model": model["name"]}),
            headers={"Authorization": f"Bearer {endpoint['api_key']}", "Content-Type": "application/json"}), stream=True)
    except BaseException:
        await client.aclose()
        runtime.gpu.release()
        raise

    async def relay():
        try:
            async for part in reply.aiter_raw():
                yield part
        finally:
            await reply.aclose()
            await client.aclose()
            runtime.chat.touch()
            runtime.gpu.release()
    if body.get("stream"):
        return StreamingResponse(relay(), reply.status_code, media_type="text/event-stream")
    parts = [part async for part in relay()]
    return JSONResponse(json.loads(b"".join(parts)), reply.status_code)

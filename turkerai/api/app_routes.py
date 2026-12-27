"""Settings, projects, assistants, memory, connections, pictures, preview and diagnostics."""

import platform
import re
import secrets
from pathlib import Path

import httpx
from fastapi import APIRouter, Request
from fastapi.responses import FileResponse, HTMLResponse, PlainTextResponse
from pydantic import BaseModel, Field

from .. import __version__, llm
from ..errors import AppError, NotFound
from ..runtime import tail
from ..settings import new_api_key
from ..stores import clean_base_url

router = APIRouter()
RELEASES = "https://api.github.com/repos/turkerkirgin/turker-ai/releases/latest"
MAX_PREVIEWS = 20


class ProjectBody(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    instructions: str = Field("", max_length=20_000)


class AssistantBody(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    icon: str = Field("", max_length=8)
    description: str = Field("", max_length=300)
    instructions: str = Field("", max_length=20_000)
    model: str | None = None
    temperature: float | None = Field(None, ge=0, le=2)
    starters: list[str] = Field(default_factory=list, max_length=6)


class MemoryBody(BaseModel):
    text: str = Field(min_length=1, max_length=300)


class ConnectionBody(BaseModel):
    name: str = Field(min_length=1, max_length=60)
    base_url: str = Field(max_length=500)
    api_key: str | None = Field(None, max_length=500)


class ImageBody(BaseModel):
    prompt: str = Field(min_length=1, max_length=3000)
    size: str = "square"
    seed: int | None = Field(None, ge=0, lt=2 ** 31)


class PreviewBody(BaseModel):
    html: str = Field(max_length=2_000_000)


def _services(request: Request):
    return request.app.state.services


@router.get("/api/ping")
def ping(request: Request, nonce: str = ""):
    return {"app": "turkerai", "version": __version__, "proof": request.app.state.keys.proof(nonce[:100])}


@router.get("/api/settings")
def settings(request: Request):
    services = _services(request)
    return {**services.settings.public(), "version": __version__, "data_dir": str(services.paths.root),
            "effective_models_dir": str(services.models_dir), "embedding": bool(services.embedding_model())}


@router.patch("/api/settings")
def change_settings(request: Request, body: dict):
    services = _services(request)
    if "api_key" in body:
        raise AppError("bad_setting", key="api_key")
    services.settings.update(body)
    return settings(request)


@router.post("/api/settings/api-key")
def renew_api_key(request: Request):
    _services(request).settings.set("api_key", new_api_key())
    return settings(request)


@router.post("/api/embedding/install")
async def install_embedding(request: Request):
    services = _services(request)
    if services.settings.get("offline"):
        raise AppError("offline")
    services.engines.install("llama")
    return services.downloads.add("embedding", "EmbeddingGemma 2", services.embedding_files())


@router.get("/api/projects")
def projects(request: Request):
    return _services(request).projects.all()


@router.post("/api/projects")
def create_project(request: Request, body: ProjectBody):
    return _services(request).projects.create(body.model_dump())


@router.get("/api/projects/{project_id}")
def project(request: Request, project_id: str):
    services = _services(request)
    return {**services.projects.get(project_id), "files": services.knowledge.for_project(project_id)}


@router.put("/api/projects/{project_id}")
def change_project(request: Request, project_id: str, body: ProjectBody):
    return _services(request).projects.update(project_id, body.model_dump())


@router.delete("/api/projects/{project_id}")
def delete_project(request: Request, project_id: str):
    """Deletes the project's files as well; its chats stay."""
    services = _services(request)
    services.projects.get(project_id)
    for file in services.knowledge.for_project(project_id):
        services.knowledge.remove(file["id"])
    services.projects.remove(project_id)
    return {"ok": True}


@router.get("/api/assistants")
def assistants(request: Request):
    return _services(request).assistants.all()


@router.post("/api/assistants")
def create_assistant(request: Request, body: AssistantBody):
    return _services(request).assistants.create(body.model_dump())


@router.put("/api/assistants/{assistant_id}")
def change_assistant(request: Request, assistant_id: str, body: AssistantBody):
    return _services(request).assistants.update(assistant_id, body.model_dump())


@router.delete("/api/assistants/{assistant_id}")
def delete_assistant(request: Request, assistant_id: str):
    _services(request).assistants.remove(assistant_id)
    return {"ok": True}


@router.get("/api/memories")
def memories(request: Request):
    return _services(request).memories.all()


@router.post("/api/memories")
def add_memory(request: Request, body: MemoryBody):
    _services(request).memories.add(body.text.strip())
    return memories(request)


@router.delete("/api/memories/{memory_id}")
def delete_memory(request: Request, memory_id: str):
    _services(request).memories.remove(memory_id)
    return memories(request)


@router.post("/api/connections")
async def add_connection(request: Request, body: ConnectionBody):
    services = _services(request)
    base_url = clean_base_url(body.base_url)
    services.check_reachable(base_url)
    found = await llm.list_models(base_url, body.api_key or "")
    services.connections.create({"name": body.name, "base_url": base_url, "api_key": body.api_key or "", "models": found})
    return services.connections.public()


@router.post("/api/connections/{connection_id}/refresh")
async def refresh_connection(request: Request, connection_id: str):
    services = _services(request)
    item = services.connections.get(connection_id)
    services.check_reachable(item["base_url"])
    services.connections.update(connection_id, {"models": await llm.list_models(item["base_url"], item["api_key"])})
    return services.connections.public()


@router.delete("/api/connections/{connection_id}")
def delete_connection(request: Request, connection_id: str):
    services = _services(request)
    services.connections.remove(connection_id)
    return services.connections.public()


@router.get("/api/images")
def images(request: Request):
    services = _services(request)
    return {"status": services.images.status(), "images": services.images.all()}


@router.post("/api/images/install")
async def install_images(request: Request):
    services = _services(request)
    if services.settings.get("offline"):
        raise AppError("offline")
    services.engines.install("sd")
    return services.downloads.add("image", "Z-Image Turbo", services.images.download_files())


@router.delete("/api/images/model")
def remove_image_model(request: Request):
    _services(request).images.remove_model()
    return {"ok": True}


@router.post("/api/images")
async def create_image(request: Request, body: ImageBody):
    return _services(request).images.create(body.prompt, body.size, body.seed)


@router.get("/api/images/{image_id}")
def image(request: Request, image_id: str):
    return _services(request).images.get(image_id)


@router.post("/api/images/{image_id}/cancel")
async def cancel_image(request: Request, image_id: str):
    await _services(request).images.cancel(image_id)
    return {"ok": True}


@router.delete("/api/images/{image_id}")
async def delete_image(request: Request, image_id: str):
    await _services(request).images.remove(image_id)
    return {"ok": True}


@router.get("/images/{image_id}")
def image_file(request: Request, image_id: str):
    services = _services(request)
    row = services.images.get(image_id)
    if not row["file"]:
        raise NotFound("image")
    return FileResponse(services.paths.images / row["file"], headers={"Cache-Control": "private, max-age=86400"})


@router.post("/api/preview")
def make_preview(request: Request, body: PreviewBody):
    """Keep a page written by the model for a moment, to show it in a sandboxed frame."""
    previews: dict[str, str] = request.app.state.previews
    key = secrets.token_urlsafe(16)
    recent = list(previews.items())[-(MAX_PREVIEWS - 1):]
    request.app.state.previews = {**dict(recent), key: body.html}
    return {"url": f"/preview/{key}"}


@router.get("/preview/{key}")
def preview(request: Request, key: str):
    html = request.app.state.previews.get(key)
    if html is None:
        raise NotFound("preview")
    return HTMLResponse(html)


@router.get("/api/update")
async def check_update(request: Request):
    """Asked for by the user only; the app never contacts GitHub on its own."""
    if _services(request).settings.get("offline"):
        raise AppError("offline")
    try:
        async with httpx.AsyncClient(timeout=10) as client:
            response = await client.get(RELEASES, headers={"Accept": "application/vnd.github+json"})
            response.raise_for_status()
            release = response.json()
    except httpx.HTTPError as error:
        raise AppError("update_failed", 502) from error
    latest = release["tag_name"].lstrip("v")
    return {"current": __version__, "latest": latest, "newer": _version(latest) > _version(__version__),
            "url": release["html_url"]}


def _version(text: str) -> tuple[int, ...]:
    return tuple(int(part) for part in re.findall(r"\d+", text)[:3])


@router.get("/api/diagnostics")
def diagnostics(request: Request):
    """Text for a bug report, without chats, keys, or the user's name in paths."""
    services = _services(request)
    computer = services.scan(True)
    lines = [f"Türker AI {__version__}", f"System: {platform.platform()} · Python {platform.python_version()}",
             f"CPU: {computer.cpu} ({computer.cores} cores)", f"RAM: {computer.ram / 2**30:.1f} GB",
             *(f"GPU: {gpu.name} {gpu.memory / 2**30:.1f} GB driver {gpu.driver or '-'}" for gpu in computer.gpus),
             f"Engine: {services.engines.status('llama')}", f"Runtime: {services.runtime.status()}",
             *(f"Model: {model['name']} {model['quant']}" for model in services.library.all())]
    for name in ("engine-chat", "engine-image"):
        lines += ["", f"--- {name}.log ---", tail(services.paths.logs / f"{name}.log", 40)]
    return PlainTextResponse(_without_home("\n".join(lines)))


def _without_home(text: str) -> str:
    """Replace the home folder, however an engine wrote it (slashes, letter case, broken letters)."""
    home = Path.home()
    parent = re.escape(str(home.parent)).replace(r"\\", r"[\\/]+")
    text = re.sub(parent + r"[\\/]+[^\\/\s\"']+", "~", text, flags=re.I)
    return re.sub(re.escape(home.name), "~", text, flags=re.I) if len(home.name) > 2 else text


@router.post("/api/quit")
def quit_app(request: Request):
    request.app.state.request_exit()
    return {"ok": True}

"""Hardware, catalog, downloads, engines and the model library."""

from fastapi import APIRouter, Request
from pydantic import BaseModel, Field

from .. import compat, library
from ..errors import AppError

router = APIRouter()


class Download(BaseModel):
    catalog_id: str | None = None
    repo: str | None = None
    file: str = Field(max_length=400)


class ImportPath(BaseModel):
    path: str = Field(max_length=1000)


class Rename(BaseModel):
    name: str = Field(min_length=1, max_length=120)


def _services(request: Request):
    return request.app.state.services


def _need_network(request: Request) -> None:
    if _services(request).settings.get("offline"):
        raise AppError("offline")


@router.get("/api/hardware")
def hardware(request: Request, refresh: bool = False):
    services = _services(request)
    if refresh:
        services.engines.retry_all()
    return {**services.scan(refresh).as_dict(), "engine": services.engines.status("llama")}


@router.get("/api/catalog")
def catalog(request: Request):
    return library.catalog_with_fit(_services(request).scan())


@router.get("/api/hub/search")
async def hub_search(request: Request, q: str = "", sort: str = "trending"):
    _need_network(request)
    return await _services(request).hub.search(q.strip()[:200], sort)


@router.get("/api/hub/model")
async def hub_model(request: Request, repo: str):
    _need_network(request)
    services = _services(request)
    return library.with_fit(await services.hub.details(repo), services.scan())


@router.post("/api/models/download")
async def download(request: Request, body: Download):
    _need_network(request)
    services = _services(request)
    if body.catalog_id:
        model = next((item for item in library.load_catalog()["models"] if item["id"] == body.catalog_id), None)
        if not model:
            raise AppError("repo_not_found", 404)
    else:
        model = await services.hub.details(body.repo or "")
    plan = library.download_plan(model, body.file, services.models_dir)
    services.engines.install("llama")  # first, so that the model can be used as soon as it arrives
    return services.downloads.add("model", plan["title"], plan["files"], plan["payload"])


@router.get("/api/models")
def models(request: Request):
    services = _services(request)
    hardware_now = services.scan()
    found = []
    for model in services.library.all():
        fit = compat.estimate(model["size"], model["meta"], hardware_now)
        found.append({**model, "fit": fit, "context": services.runtime.context_for(model)})
    return {"models": found, "connections": services.connections.public(), "runtime": services.runtime.status(),
            "engine": services.engines.status("llama"), "default": services.settings.get("default_model")}


@router.post("/api/models/import")
def import_models(request: Request, body: ImportPath):
    return _services(request).library.import_path(body.path)


@router.patch("/api/models/{model_id}")
def rename_model(request: Request, model_id: str, body: Rename):
    return _services(request).library.rename(model_id, body.name)


@router.delete("/api/models/{model_id}")
async def delete_model(request: Request, model_id: str):
    services = _services(request)
    if services.runtime.status()["model"] == model_id:
        if services.runtime.gpu.locked():
            raise AppError("model_busy", 409)
        await services.runtime.unload()
    services.library.remove(model_id)
    return {"ok": True}


@router.post("/api/runtime/unload")
async def unload(request: Request):
    services = _services(request)
    if services.runtime.gpu.locked():
        raise AppError("model_busy", 409)
    await services.runtime.unload()
    return {"ok": True}


@router.post("/api/engine/install")
async def install_engine(request: Request):
    _need_network(request)
    return {"download": _services(request).engines.install("llama")}


@router.get("/api/downloads")
def downloads(request: Request):
    return _services(request).downloads.all()


@router.post("/api/downloads/{job_id}/pause")
async def pause(request: Request, job_id: str):
    return await _services(request).downloads.pause(job_id)


@router.post("/api/downloads/{job_id}/resume")
async def resume(request: Request, job_id: str):
    _need_network(request)
    return _services(request).downloads.resume(job_id)


@router.delete("/api/downloads/{job_id}")
async def cancel(request: Request, job_id: str):
    await _services(request).downloads.remove(job_id)
    return {"ok": True}

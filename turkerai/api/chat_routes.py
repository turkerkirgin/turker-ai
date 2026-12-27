"""Chats, messages and answers."""

import asyncio
import json
from urllib.parse import quote

from fastapi import APIRouter, Request, UploadFile
from fastapi.responses import FileResponse, Response, StreamingResponse
from pydantic import BaseModel, Field

from ..documents import MAX_FILE
from ..errors import AppError, NotFound

router = APIRouter()


class ChatNew(BaseModel):
    model: str | None = None
    project_id: str | None = None
    assistant_id: str | None = None


class ChatChange(BaseModel):
    title: str | None = Field(None, max_length=200)
    pinned: bool | None = None
    project_id: str | None = None
    model: str | None = None


class Ask(BaseModel):
    text: str = Field("", max_length=500_000)
    parent_id: str | None = None
    files: list[str] = Field(default_factory=list, max_length=20)
    model: str | None = None
    think: bool = False
    web: bool = False


class Retry(BaseModel):
    model: str | None = None
    think: bool = False
    web: bool = False


def _full(request: Request, chat_id: str) -> dict:
    services, generations = request.app.state.services, request.app.state.generations
    writing = generations.of_chat(chat_id)
    return {**services.chats.get(chat_id), "messages": services.chats.path(chat_id),
            "writing": writing.message_id if writing else None}


@router.get("/api/chats")
def list_chats(request: Request, q: str = ""):
    return request.app.state.services.chats.all(q)


@router.post("/api/chats")
def create_chat(request: Request, body: ChatNew):
    services = request.app.state.services
    if body.project_id:
        services.projects.get(body.project_id)
    assistant = services.assistants.get(body.assistant_id) if body.assistant_id else None
    model = body.model or (assistant["model"] if assistant else None)
    return services.chats.create(model, body.project_id, body.assistant_id)


@router.delete("/api/chats")
async def delete_all_chats(request: Request):
    await request.app.state.generations.close()
    services = request.app.state.services
    ids = [row["id"] for row in services.db.all("SELECT id FROM chats")]
    await asyncio.to_thread(services.remove_chats, ids)
    return {"ok": True}


@router.get("/api/chats/{chat_id}")
def get_chat(request: Request, chat_id: str):
    return _full(request, chat_id)


@router.patch("/api/chats/{chat_id}")
def change_chat(request: Request, chat_id: str, body: ChatChange):
    services = request.app.state.services
    changes = body.model_dump(exclude_unset=True)
    if changes.get("project_id"):
        services.projects.get(changes["project_id"])
    changes = {key: value for key, value in changes.items() if value is not None or key in ("project_id", "model")}
    return services.chats.update(chat_id, changes)


@router.delete("/api/chats/{chat_id}")
async def delete_chat(request: Request, chat_id: str):
    await request.app.state.generations.stop(chat_id)
    request.app.state.services.remove_chats([chat_id])
    return {"ok": True}


@router.post("/api/chats/{chat_id}/ask")
async def ask(request: Request, chat_id: str, body: Ask):
    """Add the user's message (a different `parent_id` makes a new branch) and start the answer."""
    services, generations = request.app.state.services, request.app.state.generations
    if not body.text.strip() and not body.files:
        raise AppError("empty_message")
    if generations.of_chat(chat_id):
        raise AppError("already_writing", 409)
    target = services.resolve_model(body.model or services.chats.get(chat_id)["model"])
    rows = [services.knowledge.get(file_id) for file_id in body.files]
    if any(row["kind"] == "image" for row in rows) and not target["vision"]:
        raise AppError("model_cannot_see", name=target["label"])
    files = [{"id": row["id"], "name": row["name"], "kind": row["kind"], "size": row["size"]} for row in rows]
    services.chats.add_message(chat_id, body.parent_id, "user", body.text, {"files": files} if files else {})
    if body.model:
        services.chats.update(chat_id, {"model": body.model})
    leaf = services.chats.get(chat_id)["leaf_id"]
    generations.start(chat_id, leaf, body.model_dump())
    return _full(request, chat_id)


@router.post("/api/messages/{message_id}/retry")
async def retry(request: Request, message_id: str, body: Retry):
    """Write another answer to the same question."""
    services = request.app.state.services
    message = services.chats.message(message_id)
    parent = message["parent_id"] if message["role"] == "assistant" else message["id"]
    if body.model:
        services.chats.update(message["chat_id"], {"model": body.model})
    request.app.state.generations.start(message["chat_id"], parent, body.model_dump())
    return _full(request, message["chat_id"])


@router.post("/api/chats/{chat_id}/branch/{message_id}")
def select_branch(request: Request, chat_id: str, message_id: str):
    if request.app.state.generations.of_chat(chat_id):
        raise AppError("already_writing", 409)
    request.app.state.services.chats.select_branch(chat_id, message_id)
    return _full(request, chat_id)


@router.post("/api/chats/{chat_id}/stop")
async def stop(request: Request, chat_id: str):
    await request.app.state.generations.stop(chat_id)
    return {"ok": True}


@router.get("/api/messages/{message_id}/events")
async def watch(request: Request, message_id: str, start: int = 0):
    """Events of an answer from position `start`, one JSON object per line."""
    generation = request.app.state.generations.by_message(message_id)
    if not generation:
        raise NotFound("answer")

    async def lines():
        async for event in generation.watch(max(0, start)):
            yield json.dumps(event, ensure_ascii=False) + "\n"
    return StreamingResponse(lines(), media_type="application/x-ndjson")


@router.get("/api/chats/{chat_id}/export")
def export(request: Request, chat_id: str, form: str = "md"):
    name, text = request.app.state.services.chats.export(chat_id, form)
    return Response(text, media_type="application/octet-stream",
                    headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(name, safe='')}"})


@router.post("/api/files")
async def upload(request: Request, file: UploadFile, project_id: str | None = None):
    services = request.app.state.services
    if project_id:
        services.projects.get(project_id)
    data = await file.read(MAX_FILE + 1)
    return await services.knowledge.add(file.filename or "file", data, project_id)


@router.delete("/api/files/{file_id}")
def delete_file(request: Request, file_id: str):
    request.app.state.services.knowledge.remove(file_id)
    return {"ok": True}


@router.get("/files/{file_id}")
def show_picture(request: Request, file_id: str):
    knowledge = request.app.state.services.knowledge
    row = knowledge.get(file_id)
    if row["kind"] != "image":  # other types are never served, so they cannot run as a page
        raise NotFound("image")
    return FileResponse(knowledge.path_of(row), headers={"Cache-Control": "private, max-age=86400"})

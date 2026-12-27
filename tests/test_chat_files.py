"""What the model gets to read (files, projects, memory), chat list, connections."""

import base64
import io

import httpx
import pytest
from conftest import install_engine
from helpers import ask, make_gguf, wait_for
from PIL import Image

from turkerai import llm, prompts


def test_settings_project_assistant_and_memory_reach_the_model(client, model):
    client.patch("/api/settings", json={"about_me": "Marangozum", "answer_style": "Kısa yaz"})
    client.post("/api/memories", json={"text": "Kedisi var"})
    project = client.post("/api/projects", json={"name": "P", "instructions": "Proje kuralı"}).json()
    assistant = client.post("/api/assistants", json={"name": "A", "instructions": "Korsansın", "temperature": 0.2}).json()
    chat = client.post("/api/chats", json={"project_id": project["id"], "assistant_id": assistant["id"]}).json()
    system = ask(client, "SİSTEM", chat["id"])["messages"][-1]["content"]
    for part in ("Korsansın", "Proje kuralı", "Marangozum", "Kısa yaz", "Kedisi var"):
        assert part in system


def test_project_files_are_cited(client, model):
    project = client.post("/api/projects", json={"name": "P"}).json()
    client.post(f"/api/files?project_id={project['id']}", files={"file": ("ğ.txt", "Traktörün rengi kırmızı.".encode())})
    chat = client.post("/api/chats", json={"project_id": project["id"]}).json()
    answer = ask(client, "SİSTEM traktör rengi", chat["id"])["messages"][-1]
    assert answer["meta"]["sources"][0]["name"] == "ğ.txt" and "[1] (ğ.txt)" in answer["content"]
    assert client.get(f"/api/projects/{project['id']}").json()["files"][0]["name"] == "ğ.txt"
    client.delete(f"/api/projects/{project['id']}")
    assert client.get(f"/api/chats/{chat['id']}").json()["project_id"] is None


def test_attached_file_is_read_and_long_files_are_reduced(client, model, services):
    services.settings.set("context_size", 4096)
    short = client.post("/api/files", files={"file": ("a.txt", b"kisa metin")}).json()
    long = client.post("/api/files", files={"file": ("b.txt", ("dolgu satiri. " * 4000 + "sifre 1234").encode())}).json()
    answer = ask(client, "YANKI sifre", files=[short["id"], long["id"]])["messages"][-1]
    assert "kisa metin" in answer["content"] and "sifre 1234" in answer["content"]
    assert answer["meta"]["partial_files"]


def picture():
    buffer = io.BytesIO()
    Image.new("RGB", (8, 8), "red").save(buffer, "PNG")
    return buffer.getvalue()


def test_picture_needs_a_model_that_sees(client, model, services, tmp_path):
    file = client.post("/api/files", files={"file": ("a.png", picture())}).json()
    assert client.get(f"/files/{file['id']}").headers["content-type"] == "image/png"
    chat_id = client.post("/api/chats", json={}).json()["id"]
    refused = client.post(f"/api/chats/{chat_id}/ask", json={"text": "ne var", "files": [file["id"]]})
    assert refused.json()["code"] == "model_cannot_see"
    (tmp_path / "mmproj.gguf").write_bytes(make_gguf())
    services.db.update("models", model["id"], {"mmproj": str(tmp_path / "mmproj.gguf")})
    assert ask(client, "YANKI", chat_id, files=[file["id"]])["messages"][-1]["content"] == "YANKI"
    text = client.post("/api/files", files={"file": ("a.txt", b"x")}).json()
    assert client.get(f"/files/{text['id']}").status_code == 404


def test_search_pin_rename_move_export_and_delete(client, model):
    chat = ask(client, "Isparta gülleri %50")
    ask(client, "başka")
    assert [item["id"] for item in client.get("/api/chats?q=ISPARTA").json()] == [chat["id"]]
    assert [item["id"] for item in client.get("/api/chats", params={"q": "%5"}).json()] == [chat["id"]]
    client.patch(f"/api/chats/{chat['id']}", json={"pinned": True, "title": "Gül/ler"})
    assert client.get("/api/chats").json()[0]["title"] == "Gül/ler"
    exported = client.get(f"/api/chats/{chat['id']}/export")
    assert "Isparta" in exported.text and "G%C3%BCl%2Fler.md" in exported.headers["content-disposition"]
    assert client.get(f"/api/chats/{chat['id']}/export?form=json").json()["messages"][0]["role"] == "user"
    assert client.get(f"/api/chats/{chat['id']}/export?form=x").status_code == 400
    client.delete(f"/api/chats/{chat['id']}")
    assert client.get(f"/api/chats/{chat['id']}").status_code == 404
    client.delete("/api/chats")
    assert client.get("/api/chats").json() == []


def test_deleting_a_chat_deletes_its_files(client, model, services, paths):
    file = client.post("/api/files", files={"file": ("a.txt", b"ozel belge")}).json()
    project = client.post("/api/projects", json={"name": "P"}).json()
    client.post(f"/api/files?project_id={project['id']}", files={"file": ("p.txt", b"proje belgesi")})
    chat = ask(client, "oku", files=[file["id"]])
    client.delete(f"/api/chats/{chat['id']}")
    assert [row["name"] for row in services.db.all("SELECT name FROM documents")] == ["p.txt"]
    assert len(services.db.all("SELECT rowid FROM chunks_fts")) == 1 and len(list(paths.uploads.iterdir())) == 1


def test_files_that_were_never_sent_are_removed_later(client, model, services):
    sent, unsent = (client.post("/api/files", files={"file": (name, b"x")}).json()["id"] for name in ("a.txt", "b.txt"))
    ask(client, "oku", files=[sent])
    services.knowledge.discard_unsent(services.chats.all_attached_files())
    assert services.knowledge.find(unsent)
    services.db.run("UPDATE documents SET created=0")
    services.knowledge.discard_unsent(services.chats.all_attached_files())
    assert services.knowledge.find(sent) and not services.knowledge.find(unsent)


def test_answer_cut_by_a_crash_is_marked_after_restart(client, model, services):
    chat = ask(client, "selam")
    services.db.run("UPDATE messages SET status='writing' WHERE role='assistant'")
    services.chats.restore()
    assert client.get(f"/api/chats/{chat['id']}").json()["messages"][-1]["status"] == "stopped"


def test_model_is_unloaded_on_request_and_when_deleted(client, model, services):
    ask(client, "selam")
    assert client.get("/api/models").json()["runtime"]["model"] == model["id"]
    client.post("/api/runtime/unload")
    assert not services.runtime.chat.running
    ask(client, "selam")
    client.delete(f"/api/models/{model['id']}")
    assert not services.runtime.chat.running and client.get("/api/models").json()["models"] == []


def test_connection_answers_when_chosen(client, monkeypatch):
    def remote(request):
        assert request.headers["authorization"] == "Bearer sk-x"
        if request.url.path.endswith("/models"):
            return httpx.Response(200, json={"data": [{"id": "uzak-model"}]})
        return httpx.Response(200, text='data: {"choices":[{"delta":{"content":"Uzaktan"}}]}\n\ndata: [DONE]\n\n')
    real = httpx.AsyncClient
    monkeypatch.setattr(llm.httpx, "AsyncClient", lambda **options: real(**{**options, "transport": httpx.MockTransport(remote)}))
    made = client.post("/api/connections", json={"name": "S", "base_url": "https://s.com", "api_key": "sk-x"}).json()[0]
    assert made["api_key"] is True and made["models"] == ["uzak-model"]
    target = f"{made['id']}:uzak-model"
    assert ask(client, "x", model=target)["messages"][-1]["content"] == "Uzaktan"
    assert client.post(f"/api/connections/{made['id']}/refresh").status_code == 200
    client.patch("/api/settings", json={"offline": True})
    chat_id = client.post("/api/chats", json={}).json()["id"]
    assert client.post(f"/api/chats/{chat_id}/ask", json={"text": "x", "model": target}).json()["code"] == "offline"
    assert client.delete(f"/api/connections/{made['id']}").json() == []


@pytest.mark.parametrize(("status", "text", "code"), [
    (401, "", "connection_refused_key"), (429, "", "connection_limit"), (500, "x", "connection_error"),
    (400, "maximum context length exceeded", "context_full")])
def test_connection_errors_are_named(status, text, code):
    assert llm._error(status, text, local=False).code == code


def test_think_tags_split_over_pieces():
    splitter = llm.ThinkSplitter()
    pieces = [piece for part in ("a<th", "ink>b</thi", "nk>c <", "d") for piece in splitter.feed(part)] + splitter.finish()
    assert "".join(text for kind, text in pieces if kind == "think") == "b"
    assert "".join(text for kind, text in pieces if kind == "text") == "ac <d"


def test_old_messages_are_dropped_first():
    history = [{"role": role, "content": f"{number} " * 300} for number, role in enumerate(["user", "assistant"] * 5)]
    messages, trimmed = prompts.fit_history("sistem", [*history, {"role": "user", "content": "son"}], 2000, 500)
    assert trimmed and messages[0]["role"] == "system" and messages[1]["role"] == "user" and messages[-1]["content"] == "son"


def test_picture_is_sent_as_data(tmp_path):
    (tmp_path / "a.webp").write_bytes(picture())
    address = prompts.image_part(tmp_path / "a.webp")["image_url"]["url"]
    assert address.startswith("data:image/png;base64,") and base64.b64decode(address.split(",")[1]) == picture()


def test_meaning_search_uses_the_embedding_engine(client, services, paths, monkeypatch):
    install_engine(paths)
    monkeypatch.setattr(services.knowledge, "_embed_model", lambda: paths.models / "e.gguf")
    file = client.post("/api/files", files={"file": ("a.txt", "Motor yağı 500 saatte değişir.".encode())}).json()
    wait_for(lambda: not services.db.all("SELECT 1 FROM chunks WHERE embedding IS NULL"))
    hits = client.portal.call(lambda: services.knowledge.search("bakım aralığı", document_ids=[file["id"]]))
    assert hits[0]["name"] == "a.txt"

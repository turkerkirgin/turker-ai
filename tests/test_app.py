"""Access rules, model pages, pictures, local API, preview, diagnostics, translations, start-up."""

import hashlib
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

import httpx
import pytest
from conftest import ORIGIN, install_engine
from fastapi.testclient import TestClient
from helpers import ask, make_gguf, mock_client, wait_for

from turkerai import __main__ as start
from turkerai import images, instance, library, proc, security
from turkerai.api import app_routes
from turkerai.paths import STATIC_DIR, default_data_dir
from turkerai.security import Keys, load_token


@pytest.fixture
def stranger(client):
    """The same server without the session cookie."""
    return TestClient(client.app, base_url=ORIGIN)


def test_everything_needs_the_start_link(stranger, client):
    assert stranger.get("/api/chats").status_code == 401
    assert "simgesinden" in stranger.get("/").text
    assert stranger.get("/start?k=yanlis").status_code == 401
    assert stranger.get("/api/ping").json()["app"] == "turkerai"
    assert client.get("/").status_code == 200


def test_start_link_works_once(stranger, client):
    link = f"/start?k={client.app.state.keys.link_key()}"
    assert stranger.get(link).status_code == 200
    assert TestClient(client.app, base_url=ORIGIN).get(link).status_code == 401


def test_old_or_changed_links_are_refused(monkeypatch):
    keys = Keys("gizli")
    link = keys.link_key()
    assert not keys.accept_link("1" + link) and not keys.accept_link("")
    now = time.time()
    monkeypatch.setattr(security.time, "time", lambda: now + 3600)
    assert not keys.accept_link(link)


def test_cookies_of_other_local_programs_do_not_lock_the_user_out(stranger, client):
    cookie = f'x={{"a":1}}; a[0]=1; turkerai_session={client.app.state.keys.cookie}'
    assert stranger.get("/api/chats", headers={"cookie": cookie}).status_code == 200


@pytest.mark.parametrize("headers", [
    {"host": "evil.com"}, {"host": "127.0.0.1.evil.com:8775"}, {"origin": "https://evil.com"}, {"origin": "null"},
    {"origin": "http://127.0.0.1:9999"}, {"sec-fetch-site": "cross-site"}, {"sec-fetch-site": "same-site"}])
def test_other_sites_cannot_change_anything(client, headers):
    assert client.post("/api/chats", json={}, headers=headers).status_code == 403


def test_pages_have_a_strict_policy_and_previews_are_isolated(client):
    assert "script-src" not in client.get("/").headers["content-security-policy"]
    url = client.post("/api/preview", json={"html": "<script>1</script>"}).json()["url"]
    policy = client.get(url).headers["content-security-policy"]
    assert "sandbox allow-scripts;" in policy and "default-src 'none'" in policy and "allow-same-origin" not in policy
    assert client.get("/preview/yok").status_code == 404


def test_session_key_survives_a_restart(tmp_path):
    first = load_token(tmp_path / "k")
    assert load_token(tmp_path / "k") == first
    (tmp_path / "k").write_text("kisa")
    assert load_token(tmp_path / "k") != "kisa"


def test_unknown_input_is_answered_politely(client):
    assert client.post("/api/projects", json={"name": ""}).json()["code"] == "bad_request"
    assert client.patch("/api/settings", json={"api_key": "x"}).status_code == 400
    assert client.get("/api/chats/yok").json()["code"] == "not_found"


def fake_hub(services):
    data = make_gguf()
    files = [{"type": "file", "path": "M-Q4_K_M.gguf", "size": len(data), "lfs": {"oid": hashlib.sha256(data).hexdigest()}}]

    def handler(request):
        path = request.url.path
        if "/tree/" in path:
            return httpx.Response(200, json=files)
        if path == "/api/models":
            return httpx.Response(200, json=[{"id": "o/M"}])
        if path.startswith("/api/models/"):
            return httpx.Response(200, json={"sha": "a" * 40})
        return httpx.Response(200, content=data)
    services.hub._client = services.downloads._client = mock_client(handler)


def test_find_download_and_use_a_model(client, services, paths):
    install_engine(paths)
    fake_hub(services)
    assert client.get("/api/hub/search?q=m").json()[0]["repo"] == "o/M"
    found = client.get("/api/hub/model?repo=o/M").json()
    assert found["best"] == "M-Q4_K_M.gguf" and found["files"][0]["fit"]["level"] == "great" or found["files"][0]["fit"]["place"] == "cpu"
    client.post("/api/models/download", json={"repo": "o/M", "file": found["best"]})
    wait_for(lambda: client.get("/api/downloads").json()[0]["status"] == "done")
    model = client.get("/api/models").json()["models"][0]
    assert (model["name"], model["quant"], model["managed"]) == ("M", "Q4_K_M", True)
    assert ask(client, "selam")["messages"][-1]["content"] == "Merhaba"
    assert client.patch(f"/api/models/{model['id']}", json={"name": "Yeni"}).json()["name"] == "Yeni"
    client.delete(f"/api/models/{model['id']}")
    assert not Path(model["path"]).exists()


def test_offline_mode_stops_every_connection(client):
    client.patch("/api/settings", json={"offline": True})
    model = library.load_catalog()["models"][0]
    calls = [client.get("/api/hub/search"), client.get("/api/hub/model?repo=a/b"), client.get("/api/update"),
             client.post("/api/models/download", json={"catalog_id": model["id"], "file": model["files"][0]["name"]}),
             client.post("/api/engine/install"), client.post("/api/images/install"), client.post("/api/embedding/install"),
             client.post("/api/connections", json={"name": "a", "base_url": "https://s.com/v1"})]
    assert [call.json().get("code") for call in calls] == ["offline"] * len(calls)


def test_computer_catalog_and_settings_pages(client):
    assert client.get("/api/hardware?refresh=true").json()["engine"]["wanted"] == "cpu"
    assert any(model["pick"] == "best" for model in client.get("/api/catalog").json())
    changed = client.patch("/api/settings", json={"theme": "dark"}).json()
    assert changed["theme"] == "dark" and changed["embedding"] is False
    assert client.post("/api/models/download", json={"catalog_id": "yok", "file": "x"}).status_code == 404


def test_offline_mode_allows_servers_on_this_computer(client):
    client.patch("/api/settings", json={"offline": True})
    reply = client.post("/api/connections", json={"name": "a", "base_url": "http://127.0.0.1:9/v1"})
    assert reply.json()["code"] == "connection_failed"


def test_projects_assistants_and_memories_can_be_edited(client):
    project = client.post("/api/projects", json={"name": "a"}).json()
    assert client.put(f"/api/projects/{project['id']}", json={"name": "b"}).json()["name"] == "b"
    assert len(client.get("/api/projects").json()) == 1
    helper = client.post("/api/assistants", json={"name": "a", "starters": ["x"]}).json()
    assert client.put(f"/api/assistants/{helper['id']}", json={"name": "b", "starters": ["y"]}).json()["starters"] == ["y"]
    client.delete(f"/api/assistants/{helper['id']}")
    assert client.get("/api/assistants").json() == []
    memory = client.post("/api/memories", json={"text": "x"}).json()[0]
    assert client.delete(f"/api/memories/{memory['id']}").json() == []


def test_local_api_needs_to_be_enabled_and_needs_its_key(client, stranger, model):
    assert stranger.get("/v1/models").json()["code"] == "api_disabled"
    key = client.patch("/api/settings", json={"api_enabled": True}).json()["api_key"]
    assert stranger.get("/v1/models").status_code == 401
    headers = {"Authorization": f"Bearer {key}"}
    assert stranger.get("/v1/models", headers=headers).json()["data"][0]["id"] == model["name"]
    body = {"model": model["name"], "messages": [{"role": "user", "content": "selam"}]}
    assert client.post("/v1/chat/completions", headers=headers, json=body).json()["choices"][0]["message"]["content"] == "Merhaba"
    streamed = client.post("/v1/chat/completions", headers=headers, json={**body, "stream": True})
    assert "Merha" in streamed.text and not client.app.state.services.runtime.gpu.locked()
    assert client.post("/v1/chat/completions", headers=headers, json={"messages": "x"}).status_code == 400
    assert client.post("/api/settings/api-key").json()["api_key"] != key


@pytest.fixture
def painter(client, services, paths, monkeypatch):
    """Picture engine that writes a small file, or fails when the text asks for it."""
    install_engine(paths, "sd")
    services.images._model_dir.mkdir(parents=True, exist_ok=True)
    for role in images.MODEL["files"]:
        services.images._file(role).write_bytes(b"x")
    code = ("import sys,time;a=sys.argv;p=a[a.index('-p')+1]\n"
            "print('|==>| 4/8 - 1.0it/s',end='\\r',flush=True)\n"
            "time.sleep(30 if 'YAVAS' in p else 0)\n"
            "if 'HATA' in p: print('CUDA out of memory'); sys.exit(1)\n"
            "open(a[a.index('-o')+1],'wb').write(b'\\x89PNG')")
    monkeypatch.setattr(proc, "spawn", lambda command, **options: SPAWN([sys.executable, "-c", code, *command[1:]], **options))
    return client


SPAWN = proc.spawn


def test_pictures_are_made_shown_and_deleted(painter, paths):
    made = painter.post("/api/images", json={"prompt": "kedi", "size": "wide"}).json()
    assert (made["width"], made["height"]) == (1216, 832)
    wait_for(lambda: painter.get(f"/api/images/{made['id']}").json()["status"] == "done")
    assert painter.get(f"/images/{made['id']}").content == b"\x89PNG"
    assert painter.get("/api/images").json()["status"]["ready"]
    painter.delete(f"/api/images/{made['id']}")
    assert list(paths.images.iterdir()) == []


def test_picture_failures_and_cancel(painter):
    failed = painter.post("/api/images", json={"prompt": "HATA"}).json()
    row = wait_for(lambda: (r := painter.get(f"/api/images/{failed['id']}").json())["status"] == "error" and r)
    assert row["error"] == "out_of_memory"
    assert painter.get(f"/images/{failed['id']}").status_code == 404
    slow = painter.post("/api/images", json={"prompt": "YAVAS"}).json()
    wait_for(lambda: painter.get(f"/api/images/{slow['id']}").json()["progress"] > 0.4)
    painter.post(f"/api/images/{slow['id']}/cancel")
    assert painter.get(f"/api/images/{slow['id']}").json()["error"] == "cancelled"
    assert painter.post("/api/images", json={"prompt": "x", "size": "dev"}).status_code == 400
    painter.delete("/api/images/model")
    assert painter.post("/api/images", json={"prompt": "x"}).json()["code"] == "image_not_ready"


def test_diagnostics_hide_the_user_name(client, paths, monkeypatch):
    monkeypatch.setattr(app_routes.Path, "home", lambda: paths.root)
    (paths.logs / "engine-chat.log").write_text(f"load {paths.root / 'models'} failed", encoding="utf-8")
    text = client.get("/api/diagnostics").text
    assert "failed" in text and str(paths.root) not in text and "Test CPU" in text


def test_update_check_compares_versions(client, monkeypatch):
    real = httpx.AsyncClient
    reply = httpx.Response(200, json={"tag_name": "v99.0.0", "html_url": "https://github.com/x"})
    monkeypatch.setattr(httpx, "AsyncClient", lambda **options: real(transport=httpx.MockTransport(lambda _request: reply)))
    assert client.get("/api/update").json()["newer"] is True
    assert app_routes._version("1.10.0") > app_routes._version("v1.9.9")


def test_quit_is_forwarded(client):
    asked = []
    client.app.state.request_exit = lambda: asked.append(True)
    client.post("/api/quit")
    assert asked == [True]


# ---- interface files -------------------------------------------------------------------------

def texts(language):
    return json.loads((STATIC_DIR / "i18n" / f"{language}.json").read_text(encoding="utf-8"))


def test_both_languages_have_the_same_texts_and_placeholders():
    turkish, english = texts("tr"), texts("en")
    assert turkish.keys() == english.keys()
    for key, text in turkish.items():
        assert set(re.findall(r"{(\w+)}", text)) == set(re.findall(r"{(\w+)}", english[key])), key


def test_every_text_used_by_the_code_exists():
    script = "".join(file.read_text(encoding="utf-8") for file in (STATIC_DIR / "js").glob("*.js"))
    package = "".join(file.read_text(encoding="utf-8") for file in STATIC_DIR.parent.rglob("*.py"))
    codes = {f"err.{code}" for code in re.findall(r'(?:AppError|_Fatal)\("([a-z_]+)"', package)}
    assert (set(re.findall(r'\bt\("([^"]+)"', script)) | codes) - texts("en").keys() == set()


def test_interface_loads_nothing_from_other_sites(client):
    page = client.get("/").text
    assert re.findall(r'(?:src|href)="(?!/static/)([^"]+)"', page) == []
    for path in re.findall(r'(?:src|href)="(/static/[^"]+)"', page):
        assert client.get(path).status_code == 200


# ---- start-up --------------------------------------------------------------------------------

def test_data_folder_can_be_chosen(monkeypatch, tmp_path):
    monkeypatch.setenv("TURKERAI_HOME", str(tmp_path))
    assert default_data_dir() == tmp_path.resolve()
    monkeypatch.delenv("TURKERAI_HOME")
    assert "urker" in default_data_dir().name.lower()


def test_second_start_finds_the_first_but_not_an_impostor(paths, monkeypatch):
    keys = Keys("gizli")
    assert instance.running_address(paths, keys) is None
    instance.announce(paths, 5)
    answers = {"keys": keys}
    monkeypatch.setattr(instance.httpx, "get", lambda *_args, params, **_options: httpx.Response(
        200, json={"proof": answers["keys"].proof(params["nonce"])}))
    assert instance.wait_for_running(paths, keys) == "http://127.0.0.1:5"
    answers["keys"] = Keys("baska")
    assert instance.running_address(paths, keys) is None


def test_only_one_app_can_use_a_data_folder(paths):
    first, second = instance.InstanceLock(paths), instance.InstanceLock(paths)
    assert first.take() and not second.take()
    first.close()
    assert second.take()
    second.close()


def test_app_starts_answers_and_quits_as_a_program(tmp_path):
    command = [sys.executable, "-m", "turkerai", "--no-window", "--port", "0", "--data-dir", str(tmp_path / "ğ")]
    options = {"env": {**os.environ, "PYTHONIOENCODING": "utf-8"}, "stdout": subprocess.PIPE, "stderr": subprocess.DEVNULL,
               "encoding": "utf-8", "cwd": STATIC_DIR.parent.parent}
    first = subprocess.Popen(command, **options)
    try:
        link = first.stdout.readline().split(": ", 1)[1].strip()
        second = subprocess.run(command, timeout=40, **{**options})
        assert second.stdout.split(": ", 1)[1].split("/start")[0] == link.split("/start")[0]
        with httpx.Client(trust_env=False, follow_redirects=True) as browser:
            assert browser.get(link).status_code == 200
            assert browser.post(link.split("/start")[0] + "/api/quit").json() == {"ok": True}
        assert first.wait(20) == 0
    finally:
        first.kill()
        first.stdout.close()


def test_used_port_is_replaced_by_a_free_one():
    first = start._bind(0)
    port = first.getsockname()[1]
    first.listen()
    second = start._bind(port)
    assert second.getsockname()[1] != port
    first.close()
    second.close()


def test_window_falls_back_to_the_normal_browser(monkeypatch):
    opened = []
    monkeypatch.setattr(start, "_app_browser", lambda: None)
    monkeypatch.setattr(start.webbrowser, "open", opened.append)
    start.open_window("http://x")
    assert opened == ["http://x"]

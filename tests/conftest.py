import json
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).parent))

from helpers import computer, make_gguf  # noqa: E402

from turkerai import engines, hardware, proc  # noqa: E402
from turkerai.db import Database  # noqa: E402
from turkerai.paths import Paths  # noqa: E402
from turkerai.server import create_app  # noqa: E402

ORIGIN = "http://127.0.0.1:8775"


@pytest.fixture
def paths(tmp_path):
    return Paths(tmp_path / "veri ğüş").create()   # user names with Turkish letters must work


@pytest.fixture
def db(paths):
    database = Database(paths.database)
    yield database
    database.close()


@pytest.fixture
def machine(monkeypatch):
    """A fixed computer without a graphics card, so results do not depend on the real one."""
    fixed = computer(ram=16)
    monkeypatch.setattr(hardware, "scan", lambda *_: fixed)
    return fixed


@pytest.fixture
def fake_engine(monkeypatch):
    real = proc.spawn
    script = str(Path(__file__).parent / "fake_engine.py")
    monkeypatch.setattr(proc, "spawn", lambda command, **options: real([sys.executable, script, *command[1:]], **options))


def install_engine(paths, kind="llama"):
    version = engines.manifest()[kind]["version"]
    folder = paths.engines / f"{kind}-{version}-cpu"
    folder.mkdir(parents=True)
    name = engines.BINARIES[kind] + (".exe" if sys.platform == "win32" else "")
    (folder / name).touch()
    state = json.loads((paths.engines / "state.json").read_text()) if (paths.engines / "state.json").exists() else {}
    state[f"{kind}/{version}/cpu"] = {"ok": True, "device": None}
    (paths.engines / "state.json").write_text(json.dumps(state))


@pytest.fixture
def client(paths, machine, fake_engine):
    app = create_app(paths)
    with TestClient(app, base_url=ORIGIN) as test_client:
        test_client.get(f"/start?k={app.state.keys.link_key()}")
        yield test_client


@pytest.fixture
def services(client):
    return client.app.state.services


@pytest.fixture
def model(client, paths, tmp_path):
    """An installed engine and one imported model."""
    install_engine(paths)
    file = tmp_path / "Deneme-Q4_K_M.gguf"
    file.write_bytes(make_gguf())
    return client.post("/api/models/import", json={"path": str(file)}).json()[0]

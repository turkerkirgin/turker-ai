"""Download queue and engine installation."""

import asyncio
import hashlib
import io
import sys
import tarfile
import threading
import time
import zipfile

import httpx
import pytest
from helpers import computer, mock_client

from turkerai import downloads as module
from turkerai import engines
from turkerai.downloads import Downloads
from turkerai.errors import AppError, NotFound

DATA = bytes(range(256)) * 40


def server(data=DATA, status=200, fail_first=0, kind="application/octet-stream", seen=None):
    """A file server that understands Range and can break off in the middle."""
    count = {"n": 0}

    async def cut(content):
        yield content[:len(content) // 2]
        raise httpx.ReadError("gone")

    def handler(request):
        if seen is not None:
            seen.append(request)
        count["n"] += 1
        start = int(request.headers.get("range", "bytes=0-")[6:-1])
        code = 206 if "range" in request.headers and status == 200 else status
        content = data[start:]
        if count["n"] <= fail_first:
            return httpx.Response(code, content=cut(content), headers={"content-type": kind})
        return httpx.Response(code, content=content, headers={"content-type": kind})
    return mock_client(handler)


@pytest.fixture(autouse=True)
def no_waiting(monkeypatch):
    real = asyncio.sleep
    monkeypatch.setattr(module.asyncio, "sleep", lambda _seconds: real(0))


def spec(path, data=DATA, url="https://huggingface.co/f", **changes):
    return {"url": url, "path": str(path), "size": len(data), "sha256": hashlib.sha256(data).hexdigest(), **changes}


async def finish(queue, job):
    await asyncio.gather(queue._tasks[job["id"]], return_exceptions=True)
    return queue.view(job["id"])


async def test_file_is_saved_checked_and_reported(db, tmp_path):
    queue, done = Downloads(db, lambda: "", server()), []

    async def handler(payload):
        done.append(payload["name"])
    queue.on_complete("model", handler)
    job = await finish(queue, queue.add("model", "M", [spec(tmp_path / "a" / "m.gguf")], {"name": "M"}))
    assert (job["status"], job["done"], done) == ("done", len(DATA), ["M"])
    assert (tmp_path / "a" / "m.gguf").read_bytes() == DATA


async def test_broken_connection_continues_where_it_stopped(db, tmp_path):
    seen = []
    queue = Downloads(db, lambda: "", server(fail_first=2, seen=seen))
    job = await finish(queue, queue.add("model", "M", [spec(tmp_path / "m")]))
    assert job["status"] == "done"
    assert [request.headers.get("range") for request in seen] == [None, "bytes=5120-", "bytes=7680-"]


async def test_changed_file_is_thrown_away(db, tmp_path):
    queue = Downloads(db, lambda: "", server())
    job = await finish(queue, queue.add("model", "M", [spec(tmp_path / "m", sha256="0" * 64)]))
    assert (job["status"], job["error"]) == ("error", "checksum")
    assert list(tmp_path.glob("m*")) == []


@pytest.mark.parametrize(("options", "code"), [
    ({"status": 401}, "gated"), ({"status": 404}, "file_gone"), ({"status": 503}, "network"),
    ({"kind": "text/html"}, "not_a_file"), ({"data": DATA * 2}, "size_mismatch")])
async def test_failures_have_a_reason(db, tmp_path, options, code):
    queue = Downloads(db, lambda: "", server(**options))
    job = await finish(queue, queue.add("model", "M", [spec(tmp_path / "m")]))
    assert (job["status"], job["error"]) == ("error", code)


async def test_token_is_sent_to_hugging_face_only(db, tmp_path):
    seen = []
    queue = Downloads(db, lambda: "hf_gizli", server(seen=seen))
    for number, url in enumerate(("https://huggingface.co/x", "https://example.com/x", "https://huggingface.co.evil.com/x")):
        await finish(queue, queue.add("model", "M", [spec(tmp_path / str(number), url=url)]))
    assert ["authorization" in request.headers for request in seen] == [True, False, False]


async def test_pause_resume_and_remove(db, tmp_path):
    queue = Downloads(db, lambda: "", server())
    job = queue.add("model", "M", [spec(tmp_path / "m")])
    assert (await queue.pause(job["id"]))["status"] == "paused"
    (tmp_path / "m.part").write_bytes(DATA[:100])
    assert queue.add("model", "M", [spec(tmp_path / "m")])["id"] == job["id"]   # same files: resumes the old job
    assert (await finish(queue, job))["status"] == "done"
    await queue.remove(job["id"])
    assert (tmp_path / "m").exists()
    with pytest.raises(NotFound):
        queue.view(job["id"])


async def test_cancelling_removes_the_half_file(db, tmp_path):
    queue = Downloads(db, lambda: "", server())
    job = queue.add("model", "M", [spec(tmp_path / "m")])
    await queue.pause(job["id"])
    (tmp_path / "m.part").write_bytes(DATA[:100])
    await queue.remove(job["id"])
    assert not (tmp_path / "m.part").exists()


async def test_cancelling_removes_finished_parts_unless_a_model_uses_them(db, tmp_path):
    queue = Downloads(db, lambda: "", server())
    names = [tmp_path / name for name in ("bir", "ortak", "son")]
    job = queue.add("model", "M", [spec(name) for name in names])
    await queue.pause(job["id"])
    names[0].write_bytes(DATA)
    names[1].write_bytes(DATA)
    db.insert("models", {"id": "x", "name": "x", "path": "y", "mmproj": str(names[1]), "size": 1, "created": 1})
    await queue.remove(job["id"])
    assert [name.exists() for name in names] == [False, True, False]


async def test_cancel_during_the_check_releases_the_file(db, tmp_path, monkeypatch):
    started = threading.Event()

    def slow(path, stop):
        with open(path, "rb"):
            started.set()
            stop.wait(10)
        return ""
    monkeypatch.setattr(module, "file_sha256", slow)
    queue = Downloads(db, lambda: "", server())
    job = queue.add("model", "M", [spec(tmp_path / "m")])
    await asyncio.to_thread(started.wait, 10)
    await queue.remove(job["id"])
    assert list(tmp_path.glob("m*")) == [] and queue.all() == []


async def test_unpacking_is_finished_before_a_pause(db, tmp_path):
    queue, state = Downloads(db, lambda: "", server()), []
    inside = asyncio.Event()

    async def handler(_payload):
        inside.set()
        await asyncio.to_thread(time.sleep, 0.2)
        state.append("bitti")
    queue.on_complete("engine", handler)
    job = queue.add("engine", "M", [spec(tmp_path / "m")])
    await inside.wait()
    assert (await queue.pause(job["id"]))["status"] == "done" and state == ["bitti"]


async def test_planted_file_of_the_same_size_is_replaced(db, tmp_path):
    (tmp_path / "m").write_bytes(b"x" * len(DATA))
    queue = Downloads(db, lambda: "", server())
    await finish(queue, queue.add("model", "M", [spec(tmp_path / "m")]))
    assert (tmp_path / "m").read_bytes() == DATA


async def test_shared_vision_file_is_fetched_once(db, tmp_path):
    seen = []
    queue = Downloads(db, lambda: "", server(seen=seen))
    jobs = [queue.add("model", name, [spec(tmp_path / name), spec(tmp_path / "ortak")]) for name in ("a", "b")]
    assert [(await finish(queue, job))["status"] for job in jobs] == ["done", "done"]
    assert len(seen) == 3


async def test_unfinished_jobs_wait_after_a_restart(db, tmp_path):
    queue = Downloads(db, lambda: "", server())
    job = queue.add("model", "M", [spec(tmp_path / "m")])
    await queue.close()
    db.update("downloads", job["id"], {"status": "running"})
    again = Downloads(db, lambda: "", server())
    again.restore()
    assert again.view(job["id"])["status"] == "paused"


async def test_full_disk_is_noticed_before_the_download(db, tmp_path):
    with pytest.raises(AppError) as error:
        Downloads(db, lambda: "", server()).add("model", "M", [spec(tmp_path / "m", size=10 ** 16)])
    assert error.value.code == "disk_full"


# ---- engines ---------------------------------------------------------------------------------

@pytest.mark.parametrize(("machine", "first"), [
    (computer(video=8), "cuda13"), (computer(video=8, driver="560.10"), "cuda12"), (computer(video=8, driver="400.1"), "vulkan"),
    (computer(video=16, name="AMD Radeon RX 7800 XT", vendor="amd"), "vulkan"), (computer(), "cpu"),
    (computer(video=11, vendor="apple", name="Apple M4", system="macos", arch="arm64"), "metal")])
def test_best_build_is_tried_first(machine, first):
    order = engines.variant_order("llama", machine)
    assert order[0] == first
    assert machine.system == "macos" or order[-1] == "cpu"


def test_chosen_build_is_respected():
    assert engines.variant_order("llama", computer(video=8), "cpu") == ["cpu"]


def test_real_card_is_chosen_over_the_integrated_chip():
    text = "  Vulkan0: Intel(R) Iris(R) Xe Graphics (8000 MiB, 1 MiB free)\n  Vulkan1: NVIDIA GeForce RTX 4060 (8188 MiB, 1 free)\n"
    assert engines.pick_device(text) == "Vulkan1"
    assert engines.pick_device(text.splitlines()[1]) is None


def make_zip(path, names):
    with zipfile.ZipFile(path, "w") as bundle:
        for name in names:
            bundle.writestr(name, "x")


def test_archives_cannot_write_outside_their_folder(tmp_path):
    make_zip(tmp_path / "a.zip", ["../kacak.txt"])
    with pytest.raises(AppError):
        engines.extract(tmp_path / "a.zip", tmp_path / "hedef")
    with tarfile.open(tmp_path / "a.tar.gz", "w:gz") as bundle:
        info = tarfile.TarInfo("../kacak.txt")
        info.size = 1
        bundle.addfile(info, io.BytesIO(b"x"))
    with pytest.raises(tarfile.TarError):
        engines.extract(tmp_path / "a.tar.gz", tmp_path / "hedef")
    assert not (tmp_path / "kacak.txt").exists()


class Queue:
    """Records what would be downloaded."""

    def __init__(self):
        self.jobs = []

    def on_complete(self, *_):
        pass

    def add(self, kind, title, files, payload):
        self.jobs.append(payload)
        return {"payload": payload, "files": files}

    def all(self):
        return [{"kind": "engine", "payload": job, "status": "running"} for job in self.jobs]


async def test_build_that_does_not_start_is_replaced_by_the_next(paths, monkeypatch):
    queue = Queue()
    shelf = engines.Engines(paths, queue, lambda: computer(video=8), lambda: "auto")
    shelf.install("llama")
    assert queue.jobs[-1]["variant"] == "cuda13" and shelf.installing("llama")
    monkeypatch.setattr(engines.Engines, "_probe", staticmethod(lambda _kind, variant, _file: {"ok": variant != "cuda13", "device": None, "reason": "x"}))
    name = "llama-server" + (".exe" if sys.platform == "win32" else "")
    for variant in ("cuda13", "cuda12"):
        archive = paths.downloads / f"{variant}.zip"
        make_zip(archive, [f"build/{name}", "lib/ggml.dll"])
        await shelf._finish({"kind": "llama", "variant": variant, "files": [{"path": str(archive)}]})
    assert [job["variant"] for job in queue.jobs] == ["cuda13", "cuda12"]
    current = shelf.current("llama")
    assert current["variant"] == "cuda12" and (current["binary"].parent / "ggml.dll").exists()
    assert shelf.install("llama") is None
    shelf.retry_all()
    assert shelf.status("llama")["wanted"] == "cuda13"


def test_probe_reports_a_program_that_cannot_run(tmp_path):
    assert engines.Engines._probe("llama", "cpu", tmp_path / "yok")["ok"] is False


def test_every_engine_file_is_pinned():
    for kind in ("llama", "sd"):
        for builds in engines.manifest()[kind]["builds"].values():
            for files in builds.values():
                assert all(len(file["sha256"]) == 64 and file["url"].startswith("https://github.com/") for file in files)

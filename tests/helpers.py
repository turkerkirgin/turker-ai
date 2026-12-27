"""Builders shared by the tests."""

import json
import struct
import time

import httpx

from turkerai.hardware import GIB, Gpu, Hardware

SMALL_INFO = {"arch": "qwen35", "layers": 32, "context": 32768, "kv_heads": 4, "key_length": 128, "value_length": 128,
              "window": 0, "window_layers": 0, "full_interval": 0, "experts": 0, "size_label": "4B"}


def computer(ram=16, video=0, name="NVIDIA GeForce RTX 4060 Laptop GPU", vendor="nvidia", driver="610.91",
             system="windows", arch="x64", integrated=False):
    gpus = (Gpu(name, vendor, video * GIB, None, driver, integrated),) if video else ()
    return Hardware(system, arch, "Test CPU", 8, 16, ram * GIB, ram * GIB // 2, 100 * GIB, gpus)


def make_gguf(extra=b"", **meta) -> bytes:
    """A small but valid GGUF header."""
    def text(value):
        raw = value.encode()
        return struct.pack("<Q", len(raw)) + raw

    def value(item):
        if isinstance(item, str):
            return struct.pack("<I", 8) + text(item)
        if isinstance(item, list):
            return struct.pack("<IIQ", 9, 4, len(item)) + b"".join(struct.pack("<I", part) for part in item)
        return struct.pack("<II", 4, item)

    fields = {"general.architecture": "qwen35", "qwen35.block_count": 32, "qwen35.context_length": 32768,
              "qwen35.embedding_length": 2560, "qwen35.attention.head_count": 20,
              "qwen35.attention.head_count_kv": 4, **{key.replace("__", "."): item for key, item in meta.items()}}
    body = b"".join(text(key) + value(item) for key, item in fields.items())
    return b"GGUF" + struct.pack("<IQQ", 3, 0, len(fields)) + body + extra


def mock_client(handler) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.MockTransport(handler), follow_redirects=True)


def events(client, message_id, start=0) -> list[dict]:
    reply = client.get(f"/api/messages/{message_id}/events?start={start}")
    assert reply.status_code == 200, reply.text
    return [json.loads(line) for line in reply.text.splitlines()]


def ask(client, text, chat_id=None, **options) -> dict:
    """Ask, wait for the answer, and return the chat."""
    chat_id = chat_id or client.post("/api/chats", json={}).json()["id"]
    reply = client.post(f"/api/chats/{chat_id}/ask", json={"text": text, **options})
    assert reply.status_code == 200, reply.text
    events(client, reply.json()["messages"][-1]["id"])
    return client.get(f"/api/chats/{chat_id}").json()


def wait_for(check, seconds=10):
    limit = time.monotonic() + seconds
    while time.monotonic() < limit:
        value = check()
        if value:
            return value
        time.sleep(0.05)
    raise AssertionError("timed out")
